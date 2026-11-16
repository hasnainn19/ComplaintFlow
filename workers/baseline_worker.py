"""Classify new complaints with the baseline model.

Usage (from the project root, with Docker running):
    uv run python -m workers.baseline_worker

Reads complaints.raw, saves each complaint, and either saves the baseline's
answer (publishing it to complaints.classified) or forwards the complaint to
complaints.needs_llm. Stop it with Ctrl+C; it finishes the current complaint first.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import psycopg
from confluent_kafka import Consumer, Message, Producer
from pydantic import ValidationError

from pipeline.classifiers.baseline import BaselineClassifier
from pipeline.config import Settings, get_settings
from pipeline.db import connect, get_result, insert_complaint, insert_result
from pipeline.kafka import (
    TOPIC_CLASSIFIED,
    TOPIC_NEEDS_LLM,
    TOPIC_RAW,
    commit,
    dead_letter,
    decode,
    make_consumer,
    make_producer,
    retry_later,
    rewind,
    send,
)
from pipeline.logs import setup_logging
from pipeline.routing import route
from pipeline.schemas import ClassifiedEvent, ComplaintMessage, NeedsLLMMessage
from pipeline.shutdown import StopRequest

GROUP_ID = "baseline-worker"

log = logging.getLogger("baseline_worker")


def handle(
    message: Message,
    classifier: BaselineClassifier,
    conn: psycopg.Connection,
    producer: Producer,
    threshold: float,
) -> None:
    """Process one message from complaints.raw.

    Safe to run more than once for the same message: the complaint and result
    are only saved once, and downstream steps tolerate a repeated message.
    Raises if something fails that might work on another try.
    """

    try:
        complaint = decode(message, ComplaintMessage)
    except ValidationError as error:
        # Retrying cannot fix a malformed message, so park it straight away
        dead_letter(producer, message, f"Invalid message: {error}")
        log.warning("Sent invalid message at offset %s to the dead-letter topic", message.offset())
        return

    insert_complaint(conn, complaint)

    guess = classifier.predict(complaint.narrative)
    outcome = route(complaint, guess, classifier.is_known_pair(guess), threshold)

    if isinstance(outcome, NeedsLLMMessage):
        send(producer, TOPIC_NEEDS_LLM, complaint.complaint_id, outcome)
        log.info("%s -> needs LLM", complaint.complaint_id)
        return

    latency = datetime.now(timezone.utc) - complaint.enqueued_at
    insert_result(conn, outcome.model_copy(update={"latency_ms": int(latency.total_seconds() * 1000)}))

    # Publish the saved row, so a repeated message announces the same result again
    saved = get_result(conn, complaint.complaint_id)
    event = ClassifiedEvent(complaint_id=complaint.complaint_id, event="created", result=saved)
    send(producer, TOPIC_CLASSIFIED, complaint.complaint_id, event)
    log.info("%s -> %s / %s", complaint.complaint_id, saved.product, saved.issue)


def schedule_retry(
    consumer: Consumer, producer: Producer, message: Message, error: Exception, settings: Settings
) -> bool:
    """Hand a failed message to the retry topic so the worker can move on to the next one.

    Returns False if even that failed (usually Kafka itself is down). The message
    is then read again after a pause, and must not be committed.
    """

    try:
        topic = retry_later(producer, message, f"{type(error).__name__}: {error}", settings)
    except Exception:
        log.exception("Could not schedule a retry, trying the message again shortly")
        rewind(consumer, message)
        time.sleep(5)
        return False

    log.warning("Sent offset %s to %s", message.offset(), topic)
    return True


def reconnect(conn: psycopg.Connection, settings: Settings) -> psycopg.Connection:
    """Replace a dropped database connection; a broken psycopg connection never recovers on its own."""

    try:
        return connect(settings)
    except psycopg.OperationalError:
        # Still down; keep the dead connection so the next message fails and is retried
        log.warning("Database still unavailable")
        return conn


def run(settings: Settings | None = None) -> None:
    settings = settings or get_settings()

    classifier = BaselineClassifier.load(settings.baseline_model_dir)
    conn = connect(settings)
    producer = make_producer(settings)
    consumer = make_consumer(GROUP_ID, [TOPIC_RAW], settings)
    log.info("Loaded %s, waiting for complaints on %s", classifier.version, TOPIC_RAW)

    stop = StopRequest()

    try:
        while not stop.requested:
            message = consumer.poll(1.0)
            if message is None:
                continue

            if message.error():
                log.error("Kafka error: %s", message.error())
                continue

            # Checked before every message, not just after a failure, so a database that
            # came back while the worker was idle is used straight away
            if conn.broken or conn.closed:
                conn = reconnect(conn, settings)

            try:
                handle(message, classifier, conn, producer, settings.baseline_confidence_threshold)
            except Exception as error:
                log.exception("Failed at offset %s", message.offset())

                if not schedule_retry(consumer, producer, message, error, settings):
                    continue

            # Committed after success or after a retry was scheduled: either way it is taken care of
            commit(consumer, message)

    except KeyboardInterrupt:
        # Asked to stop a second time: the current message is left uncommitted and read again later
        log.info("Stopping immediately")

    finally:
        consumer.close()
        producer.flush(10)
        conn.close()
        log.info("Stopped")


def main() -> None:
    setup_logging(GROUP_ID, get_settings().log_format)
    run()


if __name__ == "__main__":
    main()
