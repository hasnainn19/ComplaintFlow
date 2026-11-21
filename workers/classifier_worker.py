"""Classify new complaints with the fine-tuned classifier.

Usage (from the project root, with Docker running):
    uv run python -m workers.classifier_worker

Reads complaints.raw, saves each complaint and the classifier's answer, and
publishes it to complaints.classified. Answers below REVIEW_CONFIDENCE_THRESHOLD
also go to complaints.review for a person to check. Stop it with Ctrl+C; it
finishes the current complaint first.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Literal

import psycopg
from confluent_kafka import Message, Producer
from pydantic import ValidationError

from pipeline.classifier import Classifier
from pipeline.config import Settings, get_settings
from pipeline.db import connect, get_result, insert_complaint, insert_result
from pipeline.kafka import (
    TOPIC_CLASSIFIED,
    TOPIC_RAW,
    TOPIC_RETRY,
    TOPIC_REVIEW,
    commit,
    dead_letter,
    decode,
    failed_attempts,
    make_consumer,
    make_producer,
    message_key,
    send,
)
from pipeline.logs import log_processed, setup_logging
from pipeline.schemas import ClassifiedEvent, ComplaintMessage, ResultRecord, ReviewRequest
from pipeline.shutdown import StopRequest
from workers.common import reconnect, schedule_retry

GROUP_ID = "classifier-worker"

# Where a message went: a final answer, an answer sent to review, a result already
# saved by an earlier attempt, or the dead-letter topic. The loop adds "retry" when handle() raises.
Outcome = Literal["done", "review", "repeat", "dlq"]

log = logging.getLogger("classifier_worker")


def handle(
    message: Message,
    classifier: Classifier,
    conn: psycopg.Connection,
    producer: Producer,
    threshold: float,
) -> Outcome:
    """Process one message from complaints.raw and return where it went.

    Safe to run more than once for the same message: a complaint that already has
    a result is announced again without being classified again. Raises if something
    fails that might work on another try.
    """

    try:
        complaint = decode(message, ComplaintMessage)
    except ValidationError as error:
        # Retrying cannot fix a malformed message, so park it straight away
        dead_letter(producer, message, f"Invalid message: {error}")
        return "dlq"

    if get_result(conn, complaint.complaint_id) is not None:
        announce(conn, producer, complaint.complaint_id)
        return "repeat"

    insert_complaint(conn, complaint)

    prediction = classifier.predict(complaint.narrative)
    needs_review = prediction.confidence < threshold

    latency = datetime.now(timezone.utc) - complaint.enqueued_at

    result = ResultRecord(
        complaint_id=complaint.complaint_id,
        product=prediction.product,
        issue=prediction.issue,
        decided_by="model",
        status="needs_review" if needs_review else "done",
        review_reason="low_confidence" if needs_review else None,
        confidence=prediction.confidence,
        model_version=classifier.version,
        latency_ms=int(latency.total_seconds() * 1000),
    )

    # Sent before saving: once a result is saved, its review message has gone out,
    # so a repeat that finds the result has nothing left to send
    if needs_review:
        review = ReviewRequest(
            **complaint.model_dump(),
            product=prediction.product,
            issue=prediction.issue,
            confidence=prediction.confidence,
            model_version=classifier.version,
            review_reason="low_confidence",
        )
        send(producer, TOPIC_REVIEW, complaint.complaint_id, review)

    insert_result(conn, result)
    announce(conn, producer, complaint.complaint_id)

    return "review" if needs_review else "done"


def announce(conn: psycopg.Connection, producer: Producer, complaint_id: str) -> None:
    """Publish the saved result, so a repeated message announces the same result again."""

    saved = get_result(conn, complaint_id)
    event = ClassifiedEvent(complaint_id=complaint_id, event="created", result=saved)
    send(producer, TOPIC_CLASSIFIED, complaint_id, event)


def run(settings: Settings | None = None) -> None:
    settings = settings or get_settings()

    classifier = Classifier.load(settings.classifier_model_dir)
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
                outcome = handle(message, classifier, conn, producer, settings.review_confidence_threshold)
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
