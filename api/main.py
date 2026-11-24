"""HTTP API for submitting complaints and reading their results.

Usage (from the project root, with Docker running):
    uv run uvicorn api.main:app --reload

Interactive docs are at http://localhost:8000/docs.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from typing import Literal
from uuid import uuid4

import psycopg
from confluent_kafka import Producer
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from api.eval_summary import load_summary
from pipeline.config import get_settings
from pipeline.db import (
    ComplaintView,
    connect,
    get_complaint,
    get_enrichment,
    get_result,
    insert_complaint,
    pipeline_stats,
    recent_complaints,
)
from pipeline.kafka import TOPIC_RAW, KafkaDeliveryError, make_producer, send
from pipeline.schemas import (
    ComplaintMessage,
    DecidedBy,
    EnrichmentRecord,
    ResultRecord,
    ResultStatus,
    ReviewReason,
    Urgency,
)

log = logging.getLogger("api")

# Enough of a complaint to recognise it on a card; the full text comes from GET /complaints/{id}
NARRATIVE_PREVIEW_CHARS = 280


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create one Kafka producer when the server starts, shared by all requests."""

    app.state.producer = make_producer()
    yield

    # Runs on shutdown: wait for any messages still being sent
    app.state.producer.flush(10)


app = FastAPI(title="ComplaintFlow API", lifespan=lifespan)

# Browsers only let the demo site call the API if the API names the site's address here.
# Requests carry a bearer token, not cookies, so credentials stay off.
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
    # Lets the site read how long to wait after a rate-limited request
    expose_headers=["Retry-After"],
)


def get_producer(request: Request) -> Producer:
    """Endpoints ask for the producer through this, so tests can swap in a fake."""

    return request.app.state.producer


def get_conn() -> Iterator[psycopg.Connection]:
    """A database connection for one request, closed when the request finishes."""

    try:
        conn = connect(get_settings())
    except psycopg.OperationalError:
        log.exception("Could not connect to the database")
        raise HTTPException(status_code=503, detail="Database unavailable")

    # The code after yield runs when the request is finished
    try:
        yield conn
    finally:
        conn.close()


class ComplaintIn(BaseModel):
    """What a caller sends to submit a complaint. Only the narrative is required."""

    # Leading and trailing spaces are removed first, so a blank narrative fails min_length
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    narrative: str = Field(min_length=20, max_length=10_000)
    company: str | None = Field(default=None, max_length=200)
    state: str | None = Field(default=None, pattern=r"^[A-Z]{2}$", examples=["DE"])


class ComplaintAccepted(BaseModel):
    complaint_id: str
    status: Literal["queued"] = "queued"


class ResultOut(BaseModel):
    """The classification as shown to callers."""

    product: str
    issue: str
    confidence: float
    decided_by: DecidedBy
    review_reason: ReviewReason | None = None
    decided_at: datetime | None = None


class EnrichmentOut(BaseModel):
    """The LLM's summary and urgency as shown to callers; costs and token counts stay internal."""

    urgency: Urgency
    urgency_reason: str
    summary: str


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


class StatsOut(BaseModel):
    """Counts of complaints at each stage, LLM use and cost, and median processing times."""

    complaints: int
    classified: int
    needs_review: int
    reviewed: int
    enriched: int

    llm_calls_today: int
    llm_daily_cap: int
    llm_cost_today_usd: float
    llm_cost_total_usd: float

    # None until something has been processed
    median_classification_ms: float | None
    median_enrichment_ms: float | None


class ApproachOut(BaseModel):
    """One approach's scores on the evaluation sample."""

    approach: str
    label: str
    in_use: bool
    sample_size: int
    run_at: datetime

    product_accuracy: float
    issue_accuracy: float
    issue_macro_f1: float
    cost_per_1000_usd: float
    median_ms: float
    p95_ms: float


class ThresholdRowOut(BaseModel):
    """What sending every answer below this confidence to review gives; None where nothing is left to score."""

    threshold: float
    review_rate: float
    kept_product_accuracy: float | None
    kept_issue_accuracy: float | None
    kept_issue_macro_f1: float | None
    reviewed_issue_accuracy: float | None


class ConfidenceThresholdOut(BaseModel):
    current_threshold: float
    rows: list[ThresholdRowOut]


class EvalSummaryOut(BaseModel):
    approaches: list[ApproachOut]
    confidence_threshold: ConfidenceThresholdOut | None


def to_result_out(result: ResultRecord) -> ResultOut:
    return ResultOut(
        product=result.product,
        issue=result.issue,
        confidence=result.confidence,
        decided_by=result.decided_by,
        review_reason=result.review_reason,
        decided_at=result.updated_at or result.created_at,
    )


def to_enrichment_out(enrichment: EnrichmentRecord) -> EnrichmentOut:
    return EnrichmentOut(
        urgency=enrichment.urgency,
        urgency_reason=enrichment.urgency_reason,
        summary=enrichment.summary,
    )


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


def check_postgres() -> None:
    with connect(get_settings()) as conn:
        conn.execute("SELECT 1")


def check_kafka(producer: Producer) -> None:
    # Asking for the topic list fails if no broker answers within the timeout
    producer.list_topics(timeout=2)


@app.get("/health", responses={503: {"description": "Postgres or Kafka is unavailable"}})
def health(producer: Producer = Depends(get_producer)) -> JSONResponse:
    """Report whether Postgres and Kafka are reachable: 200 if both are, 503 if not."""

    status = {}

    for name, check in [("postgres", check_postgres), ("kafka", lambda: check_kafka(producer))]:
        try:
            check()
            status[name] = "ok"
        except Exception:
            # Details go to the server log, not to whoever is calling
            log.exception("Health check failed: %s", name)
            status[name] = "unavailable"

    healthy = all(value == "ok" for value in status.values())

    return JSONResponse(status, status_code=200 if healthy else 503)


@app.post(
    "/complaints",
    status_code=202,
    response_model=ComplaintAccepted,
    responses={503: {"description": "The database or Kafka is unavailable; retry later"}},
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

    # Saved before sending, so a GET straight after this request finds the complaint
    insert_complaint(conn, complaint)

    try:
        send(producer, TOPIC_RAW, complaint.complaint_id, complaint)
    except KafkaDeliveryError:
        # The saved row is left behind; it is never processed, and the caller is told to retry
        log.exception("Could not queue complaint %s", complaint.complaint_id)
        raise HTTPException(status_code=503, detail="Could not queue the complaint, please retry")

    return ComplaintAccepted(complaint_id=complaint.complaint_id)


# Declared before /complaints/{complaint_id}, which would otherwise treat "recent" as an ID
@app.get("/complaints/recent", response_model=list[RecentComplaintOut])
def get_recent_complaints(
    limit: int = Query(default=50, ge=1, le=200),
    conn: psycopg.Connection = Depends(get_conn),
) -> list[RecentComplaintOut]:
    """The newest complaints first, each in its current state: queued, classified, or sent to review."""

    return [to_recent_complaint_out(view) for view in recent_complaints(conn, limit)]


@app.get("/stats", response_model=StatsOut)
def get_stats(conn: psycopg.Connection = Depends(get_conn)) -> StatsOut:
    """Totals for the whole pipeline. Today means since midnight UTC, when the daily LLM cap resets."""

    return StatsOut(**pipeline_stats(conn), llm_daily_cap=get_settings().llm_daily_cap)


@app.get("/evals/summary", response_model=EvalSummaryOut)
def get_eval_summary() -> EvalSummaryOut:
    """The scores of every approach compared on the same evaluation sample, and the confidence threshold sweep."""

    return EvalSummaryOut.model_validate(load_summary())


@app.get(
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
