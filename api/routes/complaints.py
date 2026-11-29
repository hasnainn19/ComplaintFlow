"""Submitting complaints and reading them back.

POST /complaints, GET and POST /complaints/samples, GET /complaints/recent and GET /complaints/{id}.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Literal
from uuid import uuid4

import psycopg
from confluent_kafka import Producer
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from api.dependencies import get_conn, get_producer
from api.models import (
    NARRATIVE_PREVIEW_CHARS,
    EnrichmentOut,
    ResultOut,
    to_enrichment_out,
    to_result_out,
)
from api.rate_limit import limit_try_it
from pipeline.db import (
    ComplaintView,
    RecentFilter,
    get_complaint,
    get_enrichment,
    get_result,
    insert_complaint,
    recent_complaints,
    recent_complaints_count,
)
from pipeline.kafka import TOPIC_RAW, KafkaDeliveryError, send
from pipeline.samples import example_samples, sample_complaint
from pipeline.schemas import ComplaintMessage, EnrichmentRecord, OptionalText, ResultRecord, ResultStatus

log = logging.getLogger("api")

router = APIRouter()

class ComplaintIn(BaseModel):
    """What a caller sends to submit a complaint. Only the narrative is required."""

    # Leading and trailing spaces are removed first, so a blank narrative fails min_length
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    narrative: str = Field(min_length=20, max_length=10_000)
    company: OptionalText = Field(default=None, max_length=200)
    state: OptionalText = Field(default=None, pattern=r"^[A-Z]{2}$", examples=["DE"])


class SampleOut(BaseModel):
    """A real CFPB complaint a visitor can start from, with the product and issue the consumer chose."""

    narrative: str
    company: str | None = None
    state: str | None = None
    product: str
    issue: str


class ComplaintAccepted(BaseModel):
    complaint_id: str
    status: Literal["queued"] = "queued"


class TimelineOut(BaseModel):
    """When each step happened; a step that has not happened yet is None."""

    received_at: datetime
    classified_at: datetime | None = None
    summarised_at: datetime | None = None
    reviewed_at: datetime | None = None


class ComplaintOut(BaseModel):
    complaint_id: str
    narrative: str
    date_received: date | None = None
    company: str | None = None
    state: str | None = None
    source: str
    received_at: datetime
    status: Literal["queued"] | ResultStatus
    result: ResultOut | None = None
    # None until the enrichment worker has saved one, or if it never will (daily cap, LLM unavailable)
    enrichment: EnrichmentOut | None = None
    timeline: TimelineOut


class RecentComplaintOut(BaseModel):
    complaint_id: str
    narrative_preview: str
    source: str
    received_at: datetime
    status: Literal["queued"] | ResultStatus
    result: ResultOut | None = None
    enrichment: EnrichmentOut | None = None


class RecentComplaintsOut(BaseModel):
    """One page of recent complaints, and how many the filter picks in all."""

    items: list[RecentComplaintOut]
    total: int


def to_timeline_out(
    received_at: datetime, result: ResultRecord | None, enrichment: EnrichmentRecord | None
) -> TimelineOut:
    # A person's decision updates the result row, so its last update is when it was reviewed
    reviewed = result is not None and result.decided_by == "human"

    return TimelineOut(
        received_at=received_at,
        classified_at=result.created_at if result else None,
        summarised_at=enrichment.created_at if enrichment else None,
        reviewed_at=result.updated_at if reviewed else None,
    )


def to_recent_complaint_out(view: ComplaintView) -> RecentComplaintOut:
    complaint = view.complaint

    return RecentComplaintOut(
        complaint_id=complaint["complaint_id"],
        narrative_preview=complaint["narrative"][:NARRATIVE_PREVIEW_CHARS],
        source=complaint["source"],
        received_at=complaint["received_at"],
        status=view.result.status if view.result else "queued",
        result=to_result_out(view.result) if view.result else None,
        enrichment=to_enrichment_out(view.enrichment) if view.enrichment else None,
    )


def queue_complaint(
    conn: psycopg.Connection,
    producer: Producer,
    complaint: ComplaintMessage,
    true_product: str | None = None,
    true_issue: str | None = None,
) -> ComplaintAccepted:
    """Save the complaint, then send it to the classifier."""

    # Saved before sending, so a GET straight after this request finds the complaint
    insert_complaint(conn, complaint, true_product=true_product, true_issue=true_issue)

    try:
        send(producer, TOPIC_RAW, complaint.complaint_id, complaint)
    except KafkaDeliveryError:
        # The saved row is left behind; it is never processed, and the caller is told to retry
        log.exception("Could not queue complaint %s", complaint.complaint_id)
        raise HTTPException(status_code=503, detail="Could not queue the complaint, please retry")

    return ComplaintAccepted(complaint_id=complaint.complaint_id)


SUBMIT_RESPONSES = {
    429: {"description": "This client has submitted too many complaints; wait for Retry-After seconds"},
    503: {"description": "The database or Kafka is unavailable; retry later"},
}


@router.post(
    "/complaints",
    status_code=202,
    response_model=ComplaintAccepted,
    dependencies=[Depends(limit_try_it)],
    responses=SUBMIT_RESPONSES,
)
def submit_complaint(
    body: ComplaintIn,
    conn: psycopg.Connection = Depends(get_conn),
    producer: Producer = Depends(get_producer),
) -> ComplaintAccepted:
    """Accept a complaint for classification.

    Returns 202 straight away: classification happens shortly afterwards in the
    workers. Use the returned ID with GET /complaints/{id} to see the result.
    """

    complaint = ComplaintMessage(
        complaint_id=f"api-{uuid4().hex}",
        narrative=body.narrative,
        date_received=datetime.now(timezone.utc).date(),
        company=body.company,
        state=body.state,
        source="api",
        enqueued_at=datetime.now(timezone.utc),
    )

    return queue_complaint(conn, producer, complaint)


@router.post(
    "/complaints/samples",
    status_code=202,
    response_model=ComplaintAccepted,
    dependencies=[Depends(limit_try_it)],
    responses=SUBMIT_RESPONSES,
)
def submit_sample(
    conn: psycopg.Connection = Depends(get_conn),
    producer: Producer = Depends(get_producer),
) -> ComplaintAccepted:
    """Send a real CFPB complaint, picked at random, through the pipeline.

    It counts towards the same hourly limit as POST /complaints. Its true product
    and issue are saved so the result can be checked, but are not returned.
    """

    complaint, sample = sample_complaint("sample")

    return queue_complaint(conn, producer, complaint, sample["product"], sample["issue"])


# Declared before /complaints/{complaint_id}, which would otherwise treat "samples" and "recent" as IDs
@router.get("/complaints/samples", response_model=list[SampleOut])
def get_samples() -> list[SampleOut]:
    """A fixed handful of real complaints to start from, one per product where possible."""

    return [SampleOut.model_validate(sample) for sample in example_samples()]


@router.get("/complaints/recent", response_model=RecentComplaintsOut)
def get_recent_complaints(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    show: RecentFilter = Query(default="all", description="all, waiting (for review) or high (urgency)"),
    conn: psycopg.Connection = Depends(get_conn),
) -> RecentComplaintsOut:
    """The most recently active complaints first (arrived, or decided by a reviewer), each in its current state.

    `offset` skips that many for paging, and `show` keeps only complaints waiting for review or of high urgency.
    """

    return RecentComplaintsOut(
        items=[to_recent_complaint_out(view) for view in recent_complaints(conn, limit, offset, show)],
        total=recent_complaints_count(conn, show),
    )


@router.get(
    "/complaints/{complaint_id}",
    response_model=ComplaintOut,
    responses={404: {"description": "Complaint not found"}},
)
def get_complaint_status(
    complaint_id: str, conn: psycopg.Connection = Depends(get_conn)
) -> ComplaintOut:
    """A complaint, its classification, its summary and when each step happened.

    Status is "queued" until a result is saved.
    """

    complaint = get_complaint(conn, complaint_id)
    if complaint is None:
        raise HTTPException(status_code=404, detail="Complaint not found")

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
