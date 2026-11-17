"""Failure handling shared by the workers that classify complaints."""

from __future__ import annotations

import logging
import time

import psycopg
from confluent_kafka import Consumer, Message, Producer

from pipeline.config import Settings
from pipeline.db import connect
from pipeline.kafka import retry_later, rewind

log = logging.getLogger("workers")


def schedule_retry(
    consumer: Consumer, producer: Producer, message: Message, error: Exception, settings: Settings
) -> str | None:
    """Hand a failed message to the retry topic so the worker can move on to the next one.

    Returns the topic it went to: the retry topic, or the dead-letter topic after
    the last attempt. Returns None if even that failed (usually Kafka itself is
    down); the message is then read again after a pause, and must not be committed.
    """

    try:
        topic = retry_later(producer, message, f"{type(error).__name__}: {error}", settings)
    except Exception:
        log.exception("Could not schedule a retry, trying the message again shortly")
        rewind(consumer, message)
        time.sleep(5)
        return None

    return topic


def reconnect(conn: psycopg.Connection, settings: Settings) -> psycopg.Connection:
    """Replace a dropped database connection; a broken psycopg connection never recovers on its own."""

    try:
        return connect(settings)
    except psycopg.OperationalError:
        # Still down; keep the dead connection so the next message fails and is retried
        log.warning("Database still unavailable")
        return conn
