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
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from pipeline.config import get_settings
from pipeline.db import connect, get_complaint, get_enrichment, get_result, insert_complaint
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Create one Kafka producer when the server starts, shared by all requests."""

    app.state.producer = make_producer()
    yield

    # Runs on shutdown: wait for any messages still being sent
    app.state.producer.flush(10)


app = FastAPI(title="ComplaintFlow API", lifespan=lifespan)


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


@app.get(
    "/complaints/{complaint_id}",
    response_model=ComplaintOut,
    responses={404: {"description": "Complaint not found"}},
)
def get_complaint_status(
    complaint_id: str, conn: psycopg.Connection = Depends(get_conn)
) -> ComplaintOut:
    """A complaint, its classification and its summary. Status is "queued" until a result is saved."""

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
    )
