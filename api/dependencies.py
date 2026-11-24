"""Request dependencies shared by the routes."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import psycopg
from confluent_kafka import Producer
from fastapi import HTTPException, Request

from pipeline.config import get_settings
from pipeline.db import connect

log = logging.getLogger("api")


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
