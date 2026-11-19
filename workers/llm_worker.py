"""Classify the complaints the baseline was unsure about with the LLM.

Usage (from the project root, with Docker running and LLM_API_KEY set):
    uv run python -m workers.llm_worker

Reads complaints.needs_llm, saves the LLM's answer (or the baseline's, as a
fallback) and publishes it to complaints.classified. Answers that need a person
also go to complaints.review. Stop it with Ctrl+C; it finishes the current complaint first.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Literal

import psycopg
from confluent_kafka import Message, Producer
from pydantic import ValidationError

from pipeline.classifiers.llm import LLMAnswer, LLMClassifier, load_allowed_issues
from pipeline.config import Settings, get_settings
from pipeline.db import connect, get_result, insert_result, similar_examples
from pipeline.embeddings import Embedder
from pipeline.kafka import (
    TOPIC_CLASSIFIED,
    TOPIC_NEEDS_LLM,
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
from pipeline.llm_client import OpenAIClient
from pipeline.logs import log_processed, setup_logging
from pipeline.openai_api import OpenAIUnavailable
from pipeline.redis_cache import AnswerCache, DailyCallCounter, make_redis
from pipeline.routing import fallback_to_baseline, llm_result, review_message
from pipeline.schemas import ClassifiedEvent, LLMOutput, NeedsLLMMessage, ResultRecord
from pipeline.shutdown import StopRequest
from workers.common import reconnect, schedule_retry

GROUP_ID = "llm-worker"

# Normal replies take 1 to 3 seconds; a request with no reply after this is abandoned
# and the complaint goes through the retry topic, so a stuck request holds up the worker less
REQUEST_TIMEOUT_SECONDS = 15

# Where a message went: a final LLM answer, review, the baseline's answer in review, an
# answer already saved by an earlier attempt, or the dead-letter topic.
# The loop adds "retry" when handle() raises.
Outcome = Literal["llm", "review", "baseline_fallback", "repeat", "dlq"]

log = logging.getLogger("llm_worker")


def handle(
    message: Message,
    classifier: LLMClassifier,
    cache: AnswerCache,
    counter: DailyCallCounter,
    conn: psycopg.Connection,
    producer: Producer,
    settings: Settings,
) -> Outcome:
    """Process one message from complaints.needs_llm and return where it went.

    Safe to run more than once for the same message: a complaint that already has
    a result is announced again without calling the LLM. Raises on a temporary
    failure (database, Kafka, or a temporary LLM error) so the message is retried.
    """

    try:
        needs = decode(message, NeedsLLMMessage)
    except ValidationError as error:
        dead_letter(producer, message, f"Invalid message: {error}")
        return "dlq"

    if get_result(conn, needs.complaint_id) is not None:
        announce(conn, producer, needs.complaint_id)
        return "repeat"

    result, llm = decide(needs, classifier, cache, counter, settings)

    latency = datetime.now(timezone.utc) - needs.enqueued_at
    result = result.model_copy(update={"latency_ms": int(latency.total_seconds() * 1000)})

    # Sent before saving: once a result is saved, its review message has gone out,
    # so a repeat that finds the result has nothing left to send
    if result.status == "needs_review":
        send(producer, TOPIC_REVIEW, needs.complaint_id, review_message(needs, result, llm))

    insert_result(conn, result)
    announce(conn, producer, needs.complaint_id)

    if result.decided_by == "baseline_fallback":
        return "baseline_fallback"

    return "review" if result.status == "needs_review" else "llm"


def decide(
    needs: NeedsLLMMessage,
    classifier: LLMClassifier,
    cache: AnswerCache,
    counter: DailyCallCounter,
    settings: Settings,
) -> tuple[ResultRecord, LLMOutput | None]:
    """The result to save, and the LLM's answer if there is a valid one."""

    model = classifier.client.model
    allowed_issues = classifier.allowed_issues

    if counter.count() >= settings.llm_daily_cap:
        return fallback_to_baseline(needs, "llm_unavailable"), None

    cached = cache.get(model, needs.narrative, allowed_issues)
    if cached is not None:
        answer = LLMAnswer(classification=cached, model=model, input_tokens=0, output_tokens=0, cost_usd=0.0)
        return llm_result(needs, answer, settings.llm_confidence_threshold), cached

    try:
        answer = classifier.answer(needs.narrative, needs.baseline.top_pairs)
    except OpenAIUnavailable as error:
        log.warning("LLM unavailable, saving the baseline answer: %s", error)
        return fallback_to_baseline(needs, "llm_unavailable"), None

    counter.add_call()

    if answer.classification is None:
        return fallback_to_baseline(needs, "invalid_output", answer), None

    cache.save(model, needs.narrative, answer.classification)

    return llm_result(needs, answer, settings.llm_confidence_threshold), answer.classification


def announce(conn: psycopg.Connection, producer: Producer, complaint_id: str) -> None:
    """Publish the saved result, so a repeated message announces the same result again."""

    saved = get_result(conn, complaint_id)
    event = ClassifiedEvent(complaint_id=complaint_id, event="created", result=saved)
    send(producer, TOPIC_CLASSIFIED, complaint_id, event)


def run(settings: Settings | None = None) -> None:
    settings = settings or get_settings()

    api_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None
    conn = connect(settings)
    redis = make_redis(settings)

    classifier = LLMClassifier(
        client=OpenAIClient(api_key, settings.llm_model, timeout=REQUEST_TIMEOUT_SECONDS),
        embedder=Embedder(api_key, timeout=REQUEST_TIMEOUT_SECONDS),
        # Reads conn when called, so it uses the replacement after a reconnect
        find_similar=lambda embedding: similar_examples(conn, embedding, settings.few_shot_k),
        allowed_issues=load_allowed_issues(settings.baseline_model_dir),
    )
    cache = AnswerCache(redis)
    counter = DailyCallCounter(redis)

    producer = make_producer(settings)
    consumer = make_consumer(GROUP_ID, [TOPIC_NEEDS_LLM], settings)
    log.info("Using %s, waiting for complaints on %s", settings.llm_model, TOPIC_NEEDS_LLM)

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
                outcome = handle(message, classifier, cache, counter, conn, producer, settings)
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
        redis.close()
        log.info("Stopped")


def main() -> None:
    setup_logging(GROUP_ID, get_settings().log_format)
    run()


if __name__ == "__main__":
    main()
