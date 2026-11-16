"""HTTP API for submitting complaints and reading their results.

Usage (from the project root, with Docker running):
    uv run uvicorn api.main:app --reload

Interactive docs are at http://localhost:8000/docs.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

import psycopg
from confluent_kafka import Producer
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from pipeline.config import get_settings
from pipeline.db import connect, insert_complaint
from pipeline.kafka import TOPIC_RAW, KafkaDeliveryError, make_producer, send
from pipeline.schemas import ComplaintMessage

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
    status: Literal["processing"] = "processing"


def check_postgres() -> None:
    with connect(get_settings()) as conn:
        conn.execute("SELECT 1")


def check_kafka(producer: Producer) -> None:
    # Asking for the topic list fails if no broker answers within the timeout
    producer.list_topics(timeout=2)


@app.get("/health")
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


@app.post("/complaints", status_code=202, response_model=ComplaintAccepted)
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
