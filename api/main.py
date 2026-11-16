"""HTTP API for submitting complaints and reading their results.

Usage (from the project root, with Docker running):
    uv run uvicorn api.main:app --reload

Interactive docs are at http://localhost:8000/docs.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from confluent_kafka import Producer
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from pipeline.config import get_settings
from pipeline.db import connect
from pipeline.kafka import make_producer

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
