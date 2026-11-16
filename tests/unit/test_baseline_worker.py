"""Unit tests for workers/baseline_worker.py, with fakes in place of Kafka, Postgres and the model."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from pipeline.schemas import (
    BaselineGuess,
    ClassifiedEvent,
    ComplaintMessage,
    FailedMessage,
    NeedsLLMMessage,
)
from workers import baseline_worker as worker

COMPLAINT = ComplaintMessage(
    complaint_id="8123456",
    narrative="I was charged a late fee even though I paid on time.",
    source="replay",
    enqueued_at=datetime.now(timezone.utc),
)


class FakeMessage:
    def __init__(self, value: bytes, key: bytes | None = b"8123456"):
        self._value = value
        self._key = key

    def value(self):
        return self._value

    def key(self):
        return self._key

    def topic(self):
        return "complaints.raw"

    def partition(self):
        return 0

    def offset(self):
        return 42


class FakeProducer:
    def __init__(self):
        self.sent = []

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, value))
        on_delivery(None, None)

    def flush(self, timeout):
        return 0


class FakeClassifier:
    def __init__(self, product_confidence: float, issue_confidence: float, known_pair: bool = True):
        self.guess = BaselineGuess(
            product="Credit card",
            product_confidence=product_confidence,
            issue="Fees or interest",
            issue_confidence=issue_confidence,
            model_version="baseline-v1",
        )
        self.known_pair = known_pair

    def predict(self, narrative):
        return self.guess

    def is_known_pair(self, guess):
        return self.known_pair


class FakeDatabase:
    """Stands in for the db helpers, keeping saved rows in dictionaries."""

    def __init__(self, monkeypatch):
        self.complaints = {}
        self.results = {}

        monkeypatch.setattr(worker, "insert_complaint", self.insert_complaint)
        monkeypatch.setattr(worker, "insert_result", self.insert_result)
        monkeypatch.setattr(worker, "get_result", self.get_result)

    def insert_complaint(self, conn, complaint):
        self.complaints.setdefault(complaint.complaint_id, complaint)

    def insert_result(self, conn, result):
        self.results.setdefault(result.complaint_id, result)

    def get_result(self, conn, complaint_id):
        return self.results.get(complaint_id)


@pytest.fixture
def db(monkeypatch):
    return FakeDatabase(monkeypatch)


def run_handle(classifier, producer, value: bytes = None) -> str:
    message = FakeMessage(value if value is not None else COMPLAINT.model_dump_json().encode())

    return worker.handle(message, classifier, conn=None, producer=producer, threshold=0.80)


def test_confident_complaint_is_saved_and_announced(db):
    producer = FakeProducer()

    outcome = run_handle(FakeClassifier(0.95, 0.90), producer)

    assert outcome == "baseline"
    assert "8123456" in db.complaints
    result = db.results["8123456"]
    assert (result.product, result.decided_by) == ("Credit card", "baseline")
    assert result.latency_ms >= 0

    [(topic, key, value)] = producer.sent
    assert (topic, key) == ("complaints.classified", b"8123456")
    assert ClassifiedEvent.model_validate_json(value).result == result


def test_unsure_complaint_is_saved_and_sent_to_the_llm_topic(db):
    producer = FakeProducer()

    outcome = run_handle(FakeClassifier(0.95, 0.56), producer)

    assert outcome == "needs_llm"
    assert "8123456" in db.complaints
    assert db.results == {}

    [(topic, _, value)] = producer.sent
    assert topic == "complaints.needs_llm"
    assert NeedsLLMMessage.model_validate_json(value).baseline.issue_confidence == 0.56


def test_repeated_message_saves_once_and_announces_again(db):
    producer = FakeProducer()
    classifier = FakeClassifier(0.95, 0.90)

    run_handle(classifier, producer)
    run_handle(classifier, producer)

    assert len(db.results) == 1
    first, second = (ClassifiedEvent.model_validate_json(v).result for _, _, v in producer.sent)
    assert first == second


@pytest.mark.parametrize("value", [b"not json", b'{"complaint_id": "1"}'])
def test_invalid_message_goes_to_the_dead_letter_topic(db, value):
    producer = FakeProducer()

    outcome = run_handle(FakeClassifier(0.95, 0.90), producer, value=value)

    assert outcome == "dlq"
    assert db.complaints == {}

    [(topic, _, sent)] = producer.sent
    assert topic == "complaints.dlq"
    failed = FailedMessage.model_validate_json(sent)
    assert failed.retry.target_topic == "complaints.raw"
    assert failed.retry.last_error.startswith("Invalid message")
    assert failed.message == (json.loads(value) if value.startswith(b"{") else {"raw": "not json"})
