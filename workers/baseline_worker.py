"""Classify new complaints with the baseline model.

Usage (from the project root, with Docker running):
    uv run python -m workers.baseline_worker

Reads complaints.raw, saves each complaint, and either saves the baseline's
answer (publishing it to complaints.classified) or forwards the complaint to
complaints.needs_llm. Stop it with Ctrl+C.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import psycopg
from confluent_kafka import Consumer, Message, Producer, TopicPartition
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
    send,
)
from pipeline.routing import route
from pipeline.schemas import ClassifiedEvent, ComplaintMessage, NeedsLLMMessage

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


def rewind(consumer: Consumer, message: Message) -> None:
    """Make the consumer read this message again on its next poll."""

    consumer.seek(TopicPartition(message.topic(), message.partition(), message.offset()))


def run(settings: Settings | None = None) -> None:
    settings = settings or get_settings()

    classifier = BaselineClassifier.load(settings.baseline_model_dir)
    conn = connect(settings)
    producer = make_producer(settings)
    consumer = make_consumer(GROUP_ID, [TOPIC_RAW], settings)
    log.info("Loaded %s, waiting for complaints on %s", classifier.version, TOPIC_RAW)

    try:
        while True:
            message = consumer.poll(1.0)
            if message is None:
                continue

            if message.error():
                log.error("Kafka error: %s", message.error())
                continue

            try:
                handle(message, classifier, conn, producer, settings.baseline_confidence_threshold)
            except Exception:
                # Leave the offset uncommitted and try the same message again shortly
                log.exception("Failed at offset %s, retrying", message.offset())
                rewind(consumer, message)
                time.sleep(5)

                if conn.broken or conn.closed:
                    conn = connect(settings)
                continue

            commit(consumer, message)

    except KeyboardInterrupt:
        log.info("Stopping")

    finally:
        consumer.close()
        producer.flush(10)
        conn.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()


if __name__ == "__main__":
    main()
