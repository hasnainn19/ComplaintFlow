"""End-to-end tests of the baseline worker against real Kafka and PostgreSQL started in Docker."""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import pandas as pd
import pytest
from confluent_kafka import Consumer, Message

from pipeline import db
from pipeline.classifiers.baseline import BaselineClassifier
from pipeline.config import Settings
from pipeline.kafka import (
    TOPIC_CLASSIFIED,
    TOPIC_NEEDS_LLM,
    TOPIC_RAW,
    commit,
    decode,
    make_consumer,
    make_producer,
    send,
)
from pipeline.schemas import ClassifiedEvent, ComplaintMessage, NeedsLLMMessage
from scripts import train_baseline as tb
from workers import baseline_worker

pytestmark = pytest.mark.integration

# Routing thresholds that force each path: every confidence clears 0, and none can reach 1.01
ALWAYS_TRUST = 0.0
NEVER_TRUST = 1.01

PAIRS = {
    ("Credit card", "Fees or interest"): "annual fee charged twice on my card statement",
    ("Mortgage", "Trouble during payment process"): "mortgage payment lost by the servicer escrow",
}


@pytest.fixture(scope="module")
def classifier(tmp_path_factory) -> BaselineClassifier:
    """A tiny model trained on the fly, so the tests don't need the real model files."""

    rows = [
        {
            "complaint_id": f"{product}-{i}",
            "date_received": date(2026, 1, 1) + timedelta(days=i),
            "narrative": f"{text} complaint number {i}",
            "product": product,
            "issue": issue,
        }
        for i in range(30)
        for (product, issue), text in PAIRS.items()
    ]
    frame = pd.DataFrame(rows)

    settings = tb.BaselineSettings(max_features=500, calibration_folds=2, n_jobs=1)
    model_dir = tmp_path_factory.mktemp("baseline")
    tb.save(tb.train(frame, frame, settings), model_dir)

    return BaselineClassifier.load(model_dir)


@pytest.fixture(scope="module")
def settings(database_url, kafka_bootstrap) -> Settings:
    return Settings(
        _env_file=None, database_url=database_url, kafka_bootstrap_servers=kafka_bootstrap
    )


@pytest.fixture
def conn(settings):
    with db.connect(settings) as connection:
        yield connection

        connection.execute("TRUNCATE reviews, results, complaints")


def new_complaint() -> ComplaintMessage:
    """A complaint with a fresh ID, so tests sharing the Kafka topics never see each other's messages."""

    return ComplaintMessage(
        complaint_id=f"it-{uuid4().hex}",
        narrative="I was charged the annual fee twice on my card statement.",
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


def test_confident_complaint_is_saved_and_announced(settings, conn, classifier):
    producer = make_producer(settings)
    complaint = new_complaint()
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    worker = new_consumer(settings, TOPIC_RAW)
    message = poll_for(worker, complaint.complaint_id)
    assert message is not None, "complaint never arrived on complaints.raw"

    baseline_worker.handle(message, classifier, conn, producer, threshold=ALWAYS_TRUST)
    commit(worker, message)
    worker.close()

    result = db.get_result(conn, complaint.complaint_id)
    assert result.decided_by == "baseline"
    assert (result.product, result.issue) == ("Credit card", "Fees or interest")

    listener = new_consumer(settings, TOPIC_CLASSIFIED)
    event_message = poll_for(listener, complaint.complaint_id)
    listener.close()

    assert event_message is not None, "no event on complaints.classified"
    assert decode(event_message, ClassifiedEvent).result == result


def test_unsure_complaint_goes_to_the_llm_topic(settings, conn, classifier):
    producer = make_producer(settings)
    complaint = new_complaint()
    send(producer, TOPIC_RAW, complaint.complaint_id, complaint)

    worker = new_consumer(settings, TOPIC_RAW)
    message = poll_for(worker, complaint.complaint_id)
    assert message is not None, "complaint never arrived on complaints.raw"

    baseline_worker.handle(message, classifier, conn, producer, threshold=NEVER_TRUST)
    commit(worker, message)
    worker.close()

    assert db.get_complaint(conn, complaint.complaint_id) is not None
    assert db.get_result(conn, complaint.complaint_id) is None

    listener = new_consumer(settings, TOPIC_NEEDS_LLM)
    forwarded = poll_for(listener, complaint.complaint_id)
    listener.close()

    assert forwarded is not None, "nothing on complaints.needs_llm"
    sent_on = decode(forwarded, NeedsLLMMessage)
    assert sent_on.narrative == complaint.narrative
    assert sent_on.baseline.product == "Credit card"
