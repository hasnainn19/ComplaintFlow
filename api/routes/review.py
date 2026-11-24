"""The review queue: complaints the classifier was unsure about, waiting for a person."""

from __future__ import annotations

from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from api.dependencies import get_conn
from api.routes.complaints import EnrichmentOut, ResultOut, to_enrichment_out, to_result_out
from pipeline.db import ComplaintView, review_queue

router = APIRouter()


class ReviewItemOut(BaseModel):
    """A complaint to check, in full, with the classifier's answer and the LLM's summary."""

    complaint_id: str
    narrative: str
    company: str | None = None
    state: str | None = None
    source: str
    received_at: datetime
    result: ResultOut
    enrichment: EnrichmentOut | None = None


def to_review_item_out(view: ComplaintView) -> ReviewItemOut:
    complaint = view.complaint

    return ReviewItemOut(
        complaint_id=complaint["complaint_id"],
        narrative=complaint["narrative"],
        company=complaint["company"],
        state=complaint["state"],
        source=complaint["source"],
        received_at=complaint["received_at"],
        result=to_result_out(view.result),
        enrichment=to_enrichment_out(view.enrichment) if view.enrichment else None,
    )


@router.get("/review/queue", response_model=list[ReviewItemOut])
def get_review_queue(
    limit: int = Query(default=50, ge=1, le=200),
    conn: psycopg.Connection = Depends(get_conn),
) -> list[ReviewItemOut]:
    """Complaints waiting for review, oldest first. Anyone can read the queue; deciding needs a reviewer token."""

    return [to_review_item_out(view) for view in review_queue(conn, limit)]
