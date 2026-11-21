"""PostgreSQL connection and queries for complaints and results."""

from __future__ import annotations

import hashlib
from typing import Any

import psycopg
from psycopg.rows import dict_row

from pipeline.config import Settings, get_settings
from pipeline.prompt import Example
from pipeline.schemas import ComplaintMessage, EnrichmentRecord, ResultRecord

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


def llm_calls_today(conn: psycopg.Connection) -> int:
    """How many enrichments since midnight UTC came from an LLM call, rather than a reused answer."""

    row = conn.execute(
        """
        SELECT count(*) AS calls FROM enrichments
        WHERE input_tokens > 0 AND created_at >= date_trunc('day', now(), 'UTC')
        """
    ).fetchone()

    return row["calls"]


def vector_literal(values: list[float]) -> str:
    """A vector in pgvector's text form, e.g. [0.1,0.2], for use with a ::vector cast."""

    return "[" + ",".join(str(value) for value in values) + "]"


def training_example_ids(conn: psycopg.Connection) -> set[str]:
    rows = conn.execute("SELECT complaint_id FROM training_examples").fetchall()

    return {row["complaint_id"] for row in rows}


def insert_training_examples(conn: psycopg.Connection, examples: list[dict[str, Any]]) -> None:
    """Save labelled examples with their embeddings, skipping any already saved.

    Each example has complaint_id, product, issue, narrative and embedding (a list of floats).
    """

    with conn.cursor() as cursor:
        cursor.executemany(
            """
            INSERT INTO training_examples (complaint_id, product, issue, narrative, embedding)
            VALUES (%s, %s, %s, %s, %s::vector)
            ON CONFLICT (complaint_id) DO NOTHING
            """,
            [
                (
                    example["complaint_id"],
                    example["product"],
                    example["issue"],
                    example["narrative"],
                    vector_literal(example["embedding"]),
                )
                for example in examples
            ],
        )


def similar_examples(conn: psycopg.Connection, embedding: list[float], k: int) -> list[Example]:
    """The k training examples closest to this embedding, nearest first, by cosine distance."""

    rows = conn.execute(
        """
        SELECT narrative, product, issue
        FROM training_examples
        ORDER BY embedding <=> %s::vector
        LIMIT %s
        """,
        (vector_literal(embedding), k),
    ).fetchall()

    return [Example(narrative=row["narrative"], product=row["product"], issue=row["issue"]) for row in rows]
