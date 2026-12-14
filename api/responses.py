"""The responses the API returns, built from the database.

Kept apart from the REST routes, so every way of serving the data returns the same responses.
"""

from __future__ import annotations

import psycopg

from api.eval_summary import load_summary
from api.models import (
    ComplaintOut,
    EvalSummaryOut,
    RecentComplaintsOut,
    ReviewQueueOut,
    StatsOut,
    to_enrichment_out,
    to_recent_complaint_out,
    to_result_out,
    to_review_item_out,
    to_timeline_out,
)
from pipeline.config import get_settings
from pipeline.db import (
    RecentFilter,
    get_complaint,
    get_enrichment,
    get_result,
    pipeline_stats,
    recent_complaints,
    recent_complaints_count,
    review_queue,
    review_queue_size,
)


def complaint_response(conn: psycopg.Connection, complaint_id: str) -> ComplaintOut | None:
    """A complaint with its classification, summary and timeline, or None if there is no such complaint."""

    complaint = get_complaint(conn, complaint_id)
    if complaint is None:
        return None

    result = get_result(conn, complaint_id)
    enrichment = get_enrichment(conn, complaint_id)

    # Fields are copied one by one so the CFPB labels kept for evaluation are never returned
    return ComplaintOut(
        complaint_id=complaint["complaint_id"],
        narrative=complaint["narrative"],
        date_received=complaint["date_received"],
        company=complaint["company"],
        state=complaint["state"],
        source=complaint["source"],
        received_at=complaint["received_at"],
        status=result.status if result else "queued",
        result=to_result_out(result) if result else None,
        enrichment=to_enrichment_out(enrichment) if enrichment else None,
        timeline=to_timeline_out(complaint["received_at"], result, enrichment),
    )


def recent_complaints_response(
    conn: psycopg.Connection,
    limit: int,
    offset: int = 0,
    show: RecentFilter = "all",
    exclude: str | None = None,
) -> RecentComplaintsOut:
    """One page of the most recently active complaints, and how many `show` picks in all."""

    return RecentComplaintsOut(
        items=[to_recent_complaint_out(view) for view in recent_complaints(conn, limit, offset, show, exclude)],
        total=recent_complaints_count(conn, show, exclude),
    )


def review_queue_response(conn: psycopg.Connection, limit: int, offset: int = 0) -> ReviewQueueOut:
    """One page of the complaints waiting for review, oldest first, and how many are waiting in all."""

    return ReviewQueueOut(
        items=[to_review_item_out(view) for view in review_queue(conn, limit, offset)],
        total=review_queue_size(conn),
    )


def stats_response(conn: psycopg.Connection) -> StatsOut:
    return StatsOut(**pipeline_stats(conn), llm_daily_cap=get_settings().llm_daily_cap)


def eval_summary_response() -> EvalSummaryOut:
    return EvalSummaryOut.model_validate(load_summary())
