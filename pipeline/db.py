"""PostgreSQL connection and queries for complaints, results and enrichments."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Literal

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from pipeline.config import Settings, get_settings
from pipeline.schemas import ComplaintMessage, EnrichmentRecord, ResultRecord, ReviewAction

# created_at and updated_at are filled in by the database
RESULT_COLUMNS = [
    name for name in ResultRecord.model_fields if name not in ("created_at", "updated_at")
]

INSERT_COMPLAINT = """
    INSERT INTO complaints (
        complaint_id, narrative, date_received, company, state, tags, source, true_product, true_issue
    )
    VALUES (
        %(complaint_id)s, %(narrative)s, %(date_received)s, %(company)s, %(state)s, %(tags)s,
        %(source)s, %(true_product)s, %(true_issue)s
    )
    ON CONFLICT (complaint_id) DO NOTHING
"""

INSERT_RESULT = f"""
    INSERT INTO results ({", ".join(RESULT_COLUMNS)})
    VALUES ({", ".join(f"%({name})s" for name in RESULT_COLUMNS)})
    ON CONFLICT (complaint_id) DO NOTHING
"""

ENRICHMENT_COLUMNS = [name for name in EnrichmentRecord.model_fields if name != "created_at"]

INSERT_ENRICHMENT = f"""
    INSERT INTO enrichments ({", ".join(ENRICHMENT_COLUMNS)})
    VALUES ({", ".join(f"%({name})s" for name in ENRICHMENT_COLUMNS)})
    ON CONFLICT (complaint_id) DO NOTHING
"""

# Each complaint with its result and enrichment, if they exist yet. to_jsonb turns a missing
# joined row into NULL and a present one into a single object, so each reads back in one piece.
# Which complaints a list of recent ones shows: all, those waiting for review, or high urgency
RecentFilter = Literal["all", "waiting", "high"]

RECENT_CONDITIONS: dict[RecentFilter, sql.SQL] = {
    "all": sql.SQL("TRUE"),
    "waiting": sql.SQL("r.status = 'needs_review'"),
    "high": sql.SQL("e.urgency = 'high'"),
}

RECENT_FROM = """
    FROM complaints c
    LEFT JOIN results r USING (complaint_id)
    LEFT JOIN enrichments e USING (complaint_id)
    WHERE {condition}
        AND (%(exclude)s::text IS NULL OR c.complaint_id <> %(exclude)s)
"""

RECENT_COMPLAINTS = (
    "SELECT c.*, to_jsonb(r) AS result, to_jsonb(e) AS enrichment"
    + RECENT_FROM
    + """
    -- Latest activity: when the complaint arrived, or when its result last changed (a review).
    -- GREATEST skips the NULL of a complaint without a result.
    ORDER BY GREATEST(c.received_at, r.updated_at) DESC, c.complaint_id DESC
    LIMIT %(limit)s OFFSET %(offset)s
"""
)

RECENT_COUNT = "SELECT count(*) AS total" + RECENT_FROM

# A person's decision replaces the classifier's answer; its confidence and model are kept
DECIDE_RESULT = """
    UPDATE results
    SET product = %(product)s, issue = %(issue)s, decided_by = 'human', status = 'done', updated_at = now()
    WHERE complaint_id = %(complaint_id)s
    RETURNING *
"""

INSERT_REVIEW = """
    INSERT INTO reviews (complaint_id, reviewer, action, product, issue)
    VALUES (%(complaint_id)s, %(reviewer)s, %(action)s, %(product)s, %(issue)s)
"""

# Complaints waiting for a person to check, oldest first so none waits forever
REVIEW_QUEUE = """
    SELECT c.*, to_jsonb(r) AS result, to_jsonb(e) AS enrichment
    FROM complaints c
    JOIN results r USING (complaint_id)
    LEFT JOIN enrichments e USING (complaint_id)
    WHERE r.status = 'needs_review'
    ORDER BY r.created_at, c.complaint_id
    LIMIT %(limit)s OFFSET %(offset)s
"""

# Today means since midnight UTC, the same day the daily LLM cap counts. The medians cover
# the last 24 hours, so a backlog worked through long ago does not hide the current speed.
PIPELINE_STATS = """
    SELECT
        (SELECT count(*) FROM complaints) AS complaints,
        (SELECT count(*) FROM results) AS classified,
        (SELECT count(*) FROM results WHERE status = 'needs_review') AS needs_review,
        (SELECT count(*) FROM results WHERE decided_by = 'human') AS reviewed,
        (SELECT count(*) FROM enrichments) AS enriched,

        (SELECT count(*) FROM enrichments
         WHERE input_tokens > 0 AND created_at >= date_trunc('day', now(), 'UTC')) AS llm_calls_today,
        (SELECT coalesce(sum(cost_usd), 0)::float8 FROM enrichments
         WHERE created_at >= date_trunc('day', now(), 'UTC')) AS llm_cost_today_usd,
        (SELECT coalesce(sum(cost_usd), 0)::float8 FROM enrichments) AS llm_cost_total_usd,

        (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) FROM results
         WHERE created_at >= now() - interval '24 hours') AS median_classification_ms,
        (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) FROM enrichments
         WHERE created_at >= now() - interval '24 hours') AS median_enrichment_ms
"""


@dataclass
class ComplaintView:
    """A complaints-table row with its result and enrichment, each None until it is saved."""

    complaint: dict[str, Any]
    result: ResultRecord | None
    enrichment: EnrichmentRecord | None


def connect(settings: Settings | None = None) -> psycopg.Connection:
    """Open a connection that returns rows as dictionaries.

    Autocommit is on, so each statement is saved immediately; wrap several
    statements in `with conn.transaction():` when they must succeed or fail together.
    """

    settings = settings or get_settings()

    # Without a timeout, connecting while the database is down can hang for minutes
    return psycopg.connect(
        settings.database_url, autocommit=True, row_factory=dict_row, connect_timeout=5
    )


def insert_complaint(
    conn: psycopg.Connection,
    complaint: ComplaintMessage,
    true_product: str | None = None,
    true_issue: str | None = None,
) -> bool:
    """Save a complaint unless it already exists. Returns True if it was newly saved."""

    params = complaint.model_dump(
        include={"complaint_id", "narrative", "date_received", "company", "state", "tags", "source"}
    )
    params.update(true_product=true_product, true_issue=true_issue)

    cursor = conn.execute(INSERT_COMPLAINT, params)

    return cursor.rowcount == 1


def insert_result(conn: psycopg.Connection, result: ResultRecord) -> bool:
    """Save a result unless the complaint already has one. Returns True if it was newly saved."""

    cursor = conn.execute(INSERT_RESULT, result.model_dump(include=set(RESULT_COLUMNS)))

    return cursor.rowcount == 1


def get_complaint(conn: psycopg.Connection, complaint_id: str) -> dict[str, Any] | None:
    return conn.execute(
        "SELECT * FROM complaints WHERE complaint_id = %s", (complaint_id,)
    ).fetchone()


def get_result(conn: psycopg.Connection, complaint_id: str) -> ResultRecord | None:
    row = conn.execute("SELECT * FROM results WHERE complaint_id = %s", (complaint_id,)).fetchone()

    return ResultRecord.model_validate(row) if row else None


def record_review(
    conn: psycopg.Connection, complaint_id: str, product: str, issue: str, reviewer: str
) -> tuple[ResultRecord, ReviewAction] | None:
    """Save a person's decision on a complaint waiting for review.

    Returns the updated result and whether the person confirmed or corrected the
    classifier, or None if the complaint is not waiting for review.
    """

    params = {"complaint_id": complaint_id, "product": product, "issue": issue, "reviewer": reviewer}

    with conn.transaction():
        # Locks the row, so two reviewers deciding at once cannot both succeed
        current = conn.execute(
            "SELECT product, issue FROM results WHERE complaint_id = %s AND status = 'needs_review' FOR UPDATE",
            (complaint_id,),
        ).fetchone()
        if current is None:
            return None

        unchanged = (current["product"], current["issue"]) == (product, issue)
        action: ReviewAction = "confirmed" if unchanged else "corrected"

        updated = conn.execute(DECIDE_RESULT, params).fetchone()
        conn.execute(INSERT_REVIEW, params | {"action": action})

    return ResultRecord.model_validate(updated), action


def delete_old_feed(conn: psycopg.Connection, older_than_days: int) -> int:
    """Delete feed complaints received more than this many days ago, with everything saved for them.

    Complaints a person has reviewed are kept, so a reviewer's decisions are never lost.
    Returns how many complaints were deleted.
    """

    old = """
        SELECT complaint_id FROM complaints c
        WHERE source = 'feed' AND received_at < now() - make_interval(days => %(days)s)
          AND NOT EXISTS (SELECT 1 FROM reviews r WHERE r.complaint_id = c.complaint_id)
    """
    params = {"days": older_than_days}

    # Rows that refer to a complaint go first, since the complaint cannot be deleted while they exist
    with conn.transaction():
        for table in ("enrichments", "results"):
            conn.execute(f"DELETE FROM {table} WHERE complaint_id IN ({old})", params)

        deleted = conn.execute(f"DELETE FROM complaints WHERE complaint_id IN ({old})", params)

    return deleted.rowcount


def narrative_hash(narrative: str) -> str:
    """A hash of the trimmed, lower-cased text, the same for two copies of one complaint."""

    return hashlib.sha256(narrative.strip().lower().encode()).hexdigest()


def insert_enrichment(conn: psycopg.Connection, enrichment: EnrichmentRecord) -> bool:
    """Save an enrichment unless the complaint already has one. Returns True if it was newly saved."""

    cursor = conn.execute(INSERT_ENRICHMENT, enrichment.model_dump(include=set(ENRICHMENT_COLUMNS)))

    return cursor.rowcount == 1


def get_enrichment(conn: psycopg.Connection, complaint_id: str) -> EnrichmentRecord | None:
    row = conn.execute(
        "SELECT * FROM enrichments WHERE complaint_id = %s", (complaint_id,)
    ).fetchone()

    return EnrichmentRecord.model_validate(row) if row else None


def find_enrichment_for_text(conn: psycopg.Connection, text_hash: str) -> EnrichmentRecord | None:
    """An existing enrichment of the same complaint text, made by the LLM, if there is one."""

    row = conn.execute(
        """
        SELECT * FROM enrichments
        WHERE narrative_hash = %s AND input_tokens > 0
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (text_hash,),
    ).fetchone()

    return EnrichmentRecord.model_validate(row) if row else None


def summarised_texts(conn: psycopg.Connection, text_hashes: list[str]) -> set[str]:
    """Which of these complaint texts have an LLM-made summary that a new copy would reuse."""

    rows = conn.execute(
        """
        SELECT DISTINCT narrative_hash FROM enrichments
        WHERE input_tokens > 0 AND narrative_hash = ANY(%s)
        """,
        (text_hashes,),
    ).fetchall()

    return {row["narrative_hash"] for row in rows}


def llm_calls_today(conn: psycopg.Connection) -> int:
    """How many enrichments since midnight UTC came from an LLM call, rather than a reused answer."""

    row = conn.execute(
        """
        SELECT count(*) AS calls FROM enrichments
        WHERE input_tokens > 0 AND created_at >= date_trunc('day', now(), 'UTC')
        """
    ).fetchone()

    return row["calls"]


def to_views(rows: list[dict[str, Any]]) -> list[ComplaintView]:
    """Split rows of RECENT_COMPLAINTS or REVIEW_QUEUE into each complaint and what was saved for it."""

    views = []
    for row in rows:
        result = row.pop("result")
        enrichment = row.pop("enrichment")

        views.append(
            ComplaintView(
                complaint=row,
                result=ResultRecord.model_validate(result) if result else None,
                enrichment=EnrichmentRecord.model_validate(enrichment) if enrichment else None,
            )
        )

    return views


def recent_complaints(
    conn: psycopg.Connection,
    limit: int,
    offset: int = 0,
    show: RecentFilter = "all",
    exclude: str | None = None,
) -> list[ComplaintView]:
    """The most recently active complaints first, each with whatever has been saved for it so far,
    skipping the first `offset`, keeping only those `show` picks and leaving out `exclude`.

    A complaint counts as active when it arrives and again when a reviewer decides it.
    """

    query = sql.SQL(RECENT_COMPLAINTS).format(condition=RECENT_CONDITIONS[show])
    params = {"limit": limit, "offset": offset, "exclude": exclude}

    return to_views(conn.execute(query, params).fetchall())


def recent_complaints_count(conn: psycopg.Connection, show: RecentFilter = "all", exclude: str | None = None) -> int:
    """How many complaints `show` picks, in all, leaving out `exclude`."""

    query = sql.SQL(RECENT_COUNT).format(condition=RECENT_CONDITIONS[show])

    return conn.execute(query, {"exclude": exclude}).fetchone()["total"]


def review_queue(conn: psycopg.Connection, limit: int, offset: int = 0) -> list[ComplaintView]:
    """Complaints sent to review and not yet decided, oldest first, skipping the first `offset`."""

    return to_views(conn.execute(REVIEW_QUEUE, {"limit": limit, "offset": offset}).fetchall())


def review_queue_size(conn: psycopg.Connection) -> int:
    return conn.execute("SELECT count(*) AS size FROM results WHERE status = 'needs_review'").fetchone()["size"]


def pipeline_stats(conn: psycopg.Connection) -> dict[str, Any]:
    """Complaint counts, today's LLM use and cost, and median processing times.

    The medians cover the last 24 hours, each from when the complaint was queued, and are
    None if nothing was processed in that time. The summary median includes reused answers,
    since the demo feed mostly repeats text it has already summarised.
    """

    return conn.execute(PIPELINE_STATS).fetchone()
