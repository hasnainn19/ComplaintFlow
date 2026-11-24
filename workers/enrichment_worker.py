"""Ask the LLM for a summary and urgency for each new complaint.

Usage (from the project root, with Docker running and LLM_API_KEY set):
    uv run python -m workers.enrichment_worker

Reads complaints.raw in its own consumer group, alongside the classifier, and
saves each answer to the enrichments table, then announces it on complaints.enriched.
Complaints it cannot enrich (daily
cap reached, LLM unavailable, or no valid answer) are left without a summary.
Stop it with Ctrl+C; it finishes the current complaint first.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Literal

import psycopg
from confluent_kafka import Message, Producer
from pydantic import ValidationError

from pipeline.config import Settings, get_settings
from pipeline.db import (
    connect,
    find_enrichment_for_text,
    get_enrichment,
    insert_complaint,
    insert_enrichment,
    llm_calls_today,
    narrative_hash,
)
from pipeline.enricher import Enricher
from pipeline.kafka import (
    TOPIC_ENRICHED,
    TOPIC_RAW,
    TOPIC_RETRY,
    commit,
    dead_letter,
    decode,
    failed_attempts,
    make_consumer,
    make_producer,
    message_key,
    send,
)
from pipeline.llm_client import OpenAIClient
from pipeline.logs import log_processed, setup_logging
from pipeline.openai_api import OpenAIUnavailable
from pipeline.schemas import ComplaintMessage, EnrichedEvent, EnrichmentRecord
from pipeline.shutdown import StopRequest
from workers.common import reconnect, schedule_retry

GROUP_ID = "enrichment-worker"

# Normal replies take 1 to 3 seconds; a request with no reply after this is abandoned
# and the complaint goes through the retry topic, so a stuck request holds up the worker less
REQUEST_TIMEOUT_SECONDS = 15

# Where a message went: enriched by the LLM, given an earlier answer for the same text,
# already enriched, skipped (cap reached, LLM unavailable or no valid answer), or the
# dead-letter topic. The loop adds "retry" when handle() raises.
Outcome = Literal["llm", "reused", "repeat", "capped", "unavailable", "invalid_output", "dlq"]

log = logging.getLogger("enrichment_worker")


def handle(
    message: Message,
    enricher: Enricher,
    conn: psycopg.Connection,
    producer: Producer,
    settings: Settings,
) -> Outcome:
    """Process one message from complaints.raw and return where it went.

    Safe to run more than once for the same message: a complaint that already has
    an enrichment is announced again without calling the LLM. Raises on a temporary failure (database, Kafka, or a
    temporary LLM error) so the message is retried.
    """

    try:
        complaint = decode(message, ComplaintMessage)
    except ValidationError as error:
        dead_letter(producer, message, f"Invalid message: {error}")
        return "dlq"

    if get_enrichment(conn, complaint.complaint_id) is not None:
        announce(conn, producer, complaint.complaint_id)
        return "repeat"

    # The enrichment refers to the complaint row, and this worker may get the
    # message before the classifier worker has saved it
    insert_complaint(conn, complaint)

    text_hash = narrative_hash(complaint.narrative)

    earlier = find_enrichment_for_text(conn, text_hash)
    if earlier is not None:
        reused = earlier.model_copy(
            update={"complaint_id": complaint.complaint_id, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        )
        save(conn, reused, complaint)
        announce(conn, producer, complaint.complaint_id)
        return "reused"

    if llm_calls_today(conn) >= settings.llm_daily_cap:
        return "capped"

    try:
        answer = enricher.enrich(complaint.narrative)
    except OpenAIUnavailable as error:
        log.warning("LLM unavailable, leaving the complaint without a summary: %s", error)
        return "unavailable"

    if answer.enrichment is None:
        log.warning("No valid answer for %s: %s", complaint.complaint_id, answer.last_error)
        return "invalid_output"

    record = EnrichmentRecord(
        **answer.enrichment.model_dump(),
        complaint_id=complaint.complaint_id,
        narrative_hash=text_hash,
        llm_model=answer.model,
        input_tokens=answer.input_tokens,
        output_tokens=answer.output_tokens,
        cost_usd=answer.cost_usd,
    )
    save(conn, record, complaint)
    announce(conn, producer, complaint.complaint_id)

    return "llm"


def save(conn: psycopg.Connection, record: EnrichmentRecord, complaint: ComplaintMessage) -> None:
    """Save the enrichment with the time since the complaint was first queued."""

    latency = datetime.now(timezone.utc) - complaint.enqueued_at
    insert_enrichment(conn, record.model_copy(update={"latency_ms": int(latency.total_seconds() * 1000)}))


def announce(conn: psycopg.Connection, producer: Producer, complaint_id: str) -> None:
    """Publish the saved enrichment, so a repeated message announces the same one again."""

    saved = get_enrichment(conn, complaint_id)
    event = EnrichedEvent(complaint_id=complaint_id, enrichment=saved)
    send(producer, TOPIC_ENRICHED, complaint_id, event)


def run(settings: Settings | None = None) -> None:
    settings = settings or get_settings()

    api_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    enricher = Enricher(OpenAIClient(api_key, settings.llm_model, timeout=REQUEST_TIMEOUT_SECONDS))

    conn = connect(settings)
    producer = make_producer(settings)
    consumer = make_consumer(GROUP_ID, [TOPIC_RAW], settings)
    log.info("Using %s, waiting for complaints on %s", settings.llm_model, TOPIC_RAW)

    stop = StopRequest()

    try:
        while not stop.requested:
            message = consumer.poll(1.0)
            if message is None:
                continue

            if message.error():
                log.error("Kafka error: %s", message.error())
                continue

            if conn.broken or conn.closed:
                conn = reconnect(conn, settings)

            started = time.monotonic()
            attempt = failed_attempts(message) + 1

            try:
                outcome = handle(message, enricher, conn, producer, settings)
            except Exception as error:
                log.exception("Failed at offset %s", message.offset())

                topic = schedule_retry(consumer, producer, message, error, settings)
                if topic is None:
                    continue
                outcome = "retry" if topic == TOPIC_RETRY else "dlq"

            commit(consumer, message)
            log_processed(log, message_key(message), outcome, started, attempt)

    except KeyboardInterrupt:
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
