"""GET /health: whether Postgres and Kafka are reachable."""

from __future__ import annotations

import logging

from confluent_kafka import Producer
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from api.dependencies import get_producer
from pipeline.config import get_settings
from pipeline.db import connect

log = logging.getLogger("api")

router = APIRouter()


def check_postgres() -> None:
    with connect(get_settings()) as conn:
        conn.execute("SELECT 1")


def check_kafka(producer: Producer) -> None:
    # Asking for the topic list fails if no broker answers within the timeout
    producer.list_topics(timeout=2)


@router.get("/health", responses={503: {"description": "Postgres or Kafka is unavailable"}})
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
