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
from typing import Literal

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
    TOPIC_RETRY,
    commit,
    dead_letter,
    decode,
    failed_attempts,
    make_consumer,
    make_producer,
    message_key,
    retry_later,
    rewind,
    send,
)
from pipeline.logs import log_processed, setup_logging
from pipeline.routing import route
from pipeline.schemas import ClassifiedEvent, ComplaintMessage, NeedsLLMMessage
from pipeline.shutdown import StopRequest

GROUP_ID = "baseline-worker"

# Where a message went: a baseline result, on to the LLM, or the dead-letter topic.
# The loop adds "retry" when handle() raises.
Outcome = Literal["baseline", "needs_llm", "dlq"]

log = logging.getLogger("baseline_worker")


def handle(
    message: Message,
    classifier: BaselineClassifier,
    conn: psycopg.Connection,
    producer: Producer,
    threshold: float,
) -> Outcome:
    """Process one message from complaints.raw and return where it went.

    Safe to run more than once for the same message: the complaint and result
    are only saved once, and downstream steps tolerate a repeated message.
    Raises if something fails that might work on another try.
    """

    try:
        complaint = decode(message, ComplaintMessage)
    except ValidationError as error:
        # Retrying cannot fix a malformed message, so park it straight away
        dead_letter(producer, message, f"Invalid message: {error}")
        return "dlq"

    insert_complaint(conn, complaint)

    guess = classifier.predict(complaint.narrative)
    decision = route(complaint, guess, classifier.is_known_pair(guess), threshold)

    if isinstance(decision, NeedsLLMMessage):
        send(producer, TOPIC_NEEDS_LLM, complaint.complaint_id, decision)
        return "needs_llm"

    latency = datetime.now(timezone.utc) - complaint.enqueued_at
    latency_ms = int(latency.total_seconds() * 1000)
    insert_result(conn, decision.model_copy(update={"latency_ms": latency_ms}))

    # Publish the saved row, so a repeated message announces the same result again
    saved = get_result(conn, complaint.complaint_id)
    event = ClassifiedEvent(complaint_id=complaint.complaint_id, event="created", result=saved)
    send(producer, TOPIC_CLASSIFIED, complaint.complaint_id, event)

    return "baseline"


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

            started = time.monotonic()
            attempt = failed_attempts(message) + 1

            try:
                outcome = handle(
                    message, classifier, conn, producer, settings.baseline_confidence_threshold
                )
            except Exception as error:
                log.exception("Failed at offset %s", message.offset())

                topic = schedule_retry(consumer, producer, message, error, settings)
                if topic is None:
                    continue
                outcome = "retry" if topic == TOPIC_RETRY else "dlq"

            # Committed after success or after a retry was scheduled: either way it is taken care of
            commit(consumer, message)
            log_processed(log, message_key(message), outcome, started, attempt)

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
