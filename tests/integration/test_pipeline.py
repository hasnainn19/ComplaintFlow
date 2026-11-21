"""End-to-end tests of the workers against real Kafka and PostgreSQL started in Docker."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from confluent_kafka import Consumer, Message
from psycopg import sql

from pipeline import db
from pipeline.classifier import Prediction
from pipeline.config import Settings
from pipeline.enricher import Enricher
from pipeline.kafka import (
    TOPIC_CLASSIFIED,
    TOPIC_DLQ,
    TOPIC_RAW,
    TOPIC_RETRY,
    TOPIC_REVIEW,
    commit,
    decode,
    make_consumer,
    make_producer,
    send,
)
from pipeline.llm_client import LLMReply, OpenAIClient
from pipeline.schemas import ClassifiedEvent, ComplaintMessage, FailedMessage, ReviewMessage
from workers import classifier_worker, common, enrichment_worker, retry_worker

pytestmark = pytest.mark.integration

THRESHOLD = 0.30

FAR_FUTURE = datetime(2100, 1, 1, tzinfo=timezone.utc)

REPO_ROOT = Path(__file__).parents[2]

REAL_MODEL_DIR = REPO_ROOT / "models" / "classifier" / "v1"


class StubClassifier:
    """Answers Credit card / Fees or interest with the given confidence, in place of the real model."""

    version = "classifier-v1"

    def __init__(self, confidence: float = 0.90):
        self.confidence = confidence

    def predict(self, narrative: str) -> Prediction:
        return Prediction(product="Credit card", issue="Fees or interest", confidence=self.confidence)


class FakeLLMClient:
    """Replies with a fixed summary and urgency, as JSON like the OpenAI client returns."""

    model = "gpt-6-luna"

    def complete(self, system, user, schema_name, schema) -> LLMReply:
        text = json.dumps(
            {
                "urgency": "medium",
                "urgency_reason": "A fee was charged twice, but no money is at immediate risk.",
                "summary": "The customer was charged the annual fee twice.",
            }
        )

        return LLMReply(text=text, input_tokens=400, output_tokens=60)


def new_complaint(narrative: str = "I was charged the annual fee twice on my card statement.") -> ComplaintMessage:
    """A complaint with a fresh ID, so tests sharing the Kafka topics never see each other's messages."""

    return ComplaintMessage(
        complaint_id=f"it-{uuid4().hex}",
        narrative=narrative,
        source="api",
        enqueued_at=datetime.now(timezone.utc),
    )


def new_consumer(settings: Settings, topic: str) -> Consumer:
    """A consumer in its own new group, so it reads the topic from the beginning."""

    return make_consumer(f"test-{uuid4().hex}", [topic], settings)


def poll_for(consumer: Consumer, key: str, timeout: float = 30.0) -> Message | None:
    """Wait for the message with this key, skipping messages from other tests."""

    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        message = consumer.poll(1.0)
        if message is not None and not message.error() and message.key() == key.encode():
            return message

    return None


def publish_and_receive(settings: Settings, complaint: ComplaintMessage) -> Message:
    """Put the complaint on complaints.raw and read it back, as a worker would."""

    send(make_producer(settings), TOPIC_RAW, complaint.complaint_id, complaint)

    consumer = new_consumer(settings, TOPIC_RAW)
    message = poll_for(consumer, complaint.complaint_id)
    consumer.close()

    assert message is not None, "complaint never arrived on complaints.raw"

    return message


def count_rows(conn, table: str, complaint_ids: list[str]) -> int:
    """How many rows in this table belong to the given complaints."""

    query = sql.SQL("SELECT count(*) AS n FROM {} WHERE complaint_id = ANY(%s)").format(
        sql.Identifier(table)
    )

    return conn.execute(query, (complaint_ids,)).fetchone()["n"]


def wait_for_results(conn, complaint_ids: list[str], at_least: int, timeout: float) -> int:
    """Poll the database until at least this many results are saved, or the timeout passes."""

    deadline = time.monotonic() + timeout

    while True:
        count = count_rows(conn, "results", complaint_ids)
        if count >= at_least or time.monotonic() > deadline:
            return count
        time.sleep(0.2)


def start_worker(settings: Settings) -> subprocess.Popen:
    """Run the real classifier worker as its own process, pointed at the test containers."""

    env = {
        **os.environ,
        "KAFKA_BOOTSTRAP_SERVERS": settings.kafka_bootstrap_servers,
        "DATABASE_URL": settings.database_url,
        "CLASSIFIER_MODEL_DIR": str(REAL_MODEL_DIR),
    }

    return subprocess.Popen(
        [sys.executable, "-m", "workers.classifier_worker"],
        cwd=REPO_ROOT,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def test_confident_complaint_is_saved_and_announced(settings, conn):
    producer = make_producer(settings)
    complaint = new_complaint()
    message = publish_and_receive(settings, complaint)

    outcome = classifier_worker.handle(message, StubClassifier(0.90), conn, producer, THRESHOLD)

    assert outcome == "done"
    result = db.get_result(conn, complaint.complaint_id)
    assert (result.decided_by, result.status, result.model_version) == ("model", "done", "classifier-v1")
    assert result.confidence == pytest.approx(0.90)

    listener = new_consumer(settings, TOPIC_CLASSIFIED)
    announced = poll_for(listener, complaint.complaint_id)
    listener.close()

    assert announced is not None, "no event on complaints.classified"
    assert decode(announced, ClassifiedEvent).result == result


def test_unsure_complaint_is_saved_and_sent_to_review(settings, conn):
    producer = make_producer(settings)
    complaint = new_complaint()
    message = publish_and_receive(settings, complaint)

    outcome = classifier_worker.handle(message, StubClassifier(0.12), conn, producer, THRESHOLD)

    assert outcome == "review"
    assert db.get_result(conn, complaint.complaint_id).review_reason == "low_confidence"

    listener = new_consumer(settings, TOPIC_REVIEW)
    review = poll_for(listener, complaint.complaint_id)
    listener.close()

    assert review is not None, "no review message for the unsure answer"
    assert decode(review, ReviewMessage).confidence == pytest.approx(0.12)


def test_both_workers_handle_every_complaint_in_their_own_groups(settings, conn):
    producer = make_producer(settings)
    complaint = new_complaint()
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    # Each worker's group reads complaints.raw on its own, so each gets the complaint
    classifier_group = make_consumer(f"test-classifier-{uuid4().hex}", [TOPIC_RAW], settings)
    enrichment_group = make_consumer(f"test-enrichment-{uuid4().hex}", [TOPIC_RAW], settings)

    for_classifier = poll_for(classifier_group, complaint.complaint_id)
    for_enrichment = poll_for(enrichment_group, complaint.complaint_id)
    assert for_classifier is not None and for_enrichment is not None

    # The enrichment worker goes first, saving the complaint row its enrichment needs
    enrichment_worker.handle(for_enrichment, Enricher(FakeLLMClient()), conn, producer, settings)
    classifier_worker.handle(for_classifier, StubClassifier(), conn, producer, THRESHOLD)

    classifier_group.close()
    enrichment_group.close()

    assert count_rows(conn, "complaints", [complaint.complaint_id]) == 1
    assert db.get_result(conn, complaint.complaint_id).decided_by == "model"
    assert db.get_enrichment(conn, complaint.complaint_id).summary.startswith("The customer")


def test_enrichment_is_saved_with_its_cost_and_reused_for_the_same_text(settings, conn):
    producer = make_producer(settings)
    enricher = Enricher(FakeLLMClient())
    first, repeat = new_complaint(), new_complaint()

    first_outcome = enrichment_worker.handle(publish_and_receive(settings, first), enricher, conn, producer, settings)
    repeat_outcome = enrichment_worker.handle(publish_and_receive(settings, repeat), enricher, conn, producer, settings)

    assert (first_outcome, repeat_outcome) == ("llm", "reused")

    saved = db.get_enrichment(conn, first.complaint_id)
    assert (saved.urgency, saved.input_tokens, saved.output_tokens) == ("medium", 400, 60)
    assert saved.cost_usd > 0
    assert saved.latency_ms is not None

    reused = db.get_enrichment(conn, repeat.complaint_id)
    assert (reused.summary, reused.input_tokens, reused.cost_usd) == (saved.summary, 0, 0)
    assert db.llm_calls_today(conn) == 1


def test_without_an_api_key_the_complaint_is_left_without_a_summary(settings, conn):
    # The real client with no key, so the unavailable path is the real one
    enricher = Enricher(OpenAIClient(api_key=None, model="gpt-6-luna"))
    complaint = new_complaint()

    outcome = enrichment_worker.handle(
        publish_and_receive(settings, complaint), enricher, conn, make_producer(settings), settings
    )

    assert outcome == "unavailable"
    assert db.get_complaint(conn, complaint.complaint_id) is not None
    assert db.get_enrichment(conn, complaint.complaint_id) is None


def test_crash_before_commit_redelivers_the_message_and_saves_once(settings, conn):
    producer = make_producer(settings)
    complaint = new_complaint()
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    # All three consumers share one group, like copies of the same worker
    group = f"test-{uuid4().hex}"

    # The first worker does all the work but stops before committing the offset.
    # Closing without a commit stands in for a crash; after a real crash Kafka
    # would wait for the session timeout before handing the partition on
    first = make_consumer(group, [TOPIC_RAW], settings)
    message = poll_for(first, complaint.complaint_id)
    assert message is not None, "complaint never arrived on complaints.raw"

    classifier_worker.handle(message, StubClassifier(), conn, producer, THRESHOLD)
    first.close()

    # The replacement worker is given the same message again, and processes it again
    second = make_consumer(group, [TOPIC_RAW], settings)
    redelivered = poll_for(second, complaint.complaint_id)
    assert redelivered is not None, "message was not redelivered after the crash"
    assert redelivered.offset() == message.offset()

    assert classifier_worker.handle(redelivered, StubClassifier(), conn, producer, THRESHOLD) == "repeat"
    commit(second, redelivered)
    second.close()

    # Processed twice, saved once
    assert count_rows(conn, "results", [complaint.complaint_id]) == 1

    # Now that the offset is committed, the group does not see the message again
    third = make_consumer(group, [TOPIC_RAW], settings)
    assert poll_for(third, complaint.complaint_id, timeout=10) is None
    third.close()


def test_message_that_always_fails_is_dead_lettered_after_the_last_retry(settings):
    producer = make_producer(settings)
    complaint = new_complaint()
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    # A closed connection makes every attempt fail, like a database that never comes back
    broken_conn = db.connect(settings)
    broken_conn.close()

    raw = new_consumer(settings, TOPIC_RAW)
    retries = new_consumer(settings, TOPIC_RETRY)
    last_attempt = settings.max_retry_attempts + 1

    # Play both workers' parts in turn: each failure is scheduled for a retry,
    # until the failure after the last retry, which goes to the dead-letter topic
    for attempt in range(1, last_attempt + 1):
        message = poll_for(raw, complaint.complaint_id)
        assert message is not None, f"attempt {attempt} never arrived on complaints.raw"

        # What the classifier worker's loop does when handle() raises
        with pytest.raises(Exception) as failure:
            classifier_worker.handle(message, StubClassifier(), broken_conn, producer, THRESHOLD)
        assert common.schedule_retry(raw, producer, message, failure.value, settings)
        commit(raw, message)

        if attempt == last_attempt:
            break

        retry_message = poll_for(retries, complaint.complaint_id)
        assert retry_message is not None, f"attempt {attempt} was not scheduled for a retry"

        # Counts up each round only if the attempt header survived the trip through Kafka
        assert decode(retry_message, FailedMessage).retry.attempt == attempt

        # Pretend the wait is over, skipping the real 5s, 30s and 120s backoff
        assert retry_worker.handle(retry_message, producer, now=FAR_FUTURE) == 0
        commit(retries, retry_message)

    raw.close()
    retries.close()

    dead_letters = new_consumer(settings, TOPIC_DLQ)
    dead = poll_for(dead_letters, complaint.complaint_id)
    dead_letters.close()

    assert dead is not None, "message never reached complaints.dlq"
    failed = decode(dead, FailedMessage)
    assert failed.retry.attempt == last_attempt
    assert failed.retry.target_topic == TOPIC_RAW
    assert "OperationalError" in failed.retry.last_error
    assert ComplaintMessage.model_validate(failed.message) == complaint


@pytest.mark.skipif(not (REAL_MODEL_DIR / "model.onnx").exists(), reason="needs the trained classifier in models/")
def test_worker_killed_mid_replay_loses_nothing_and_saves_nothing_twice(settings, conn):
    producer = make_producer(settings)
    complaints = [new_complaint() for _ in range(200)]
    for complaint in complaints:
        send(producer, TOPIC_RAW, complaint.complaint_id, complaint)
    ids = [complaint.complaint_id for complaint in complaints]

    # Kill the worker outright once it is part way through: no chance to finish or commit
    first = start_worker(settings)
    done_at_kill = wait_for_results(conn, ids, at_least=20, timeout=90)
    first.kill()
    first.wait()

    assert 0 < done_at_kill < len(ids), "the worker was not stopped part way through"

    # Kafka hands the dead worker's partitions to the new one only after its session
    # times out (45 seconds by default), so allow for that wait as well as the model's
    second = start_worker(settings)
    try:
        done = wait_for_results(conn, ids, at_least=len(ids), timeout=180)
    finally:
        second.terminate()
        second.wait()

    assert done == len(ids), f"{len(ids) - done} complaints were lost"

    assert count_rows(conn, "complaints", ids) == len(ids)
