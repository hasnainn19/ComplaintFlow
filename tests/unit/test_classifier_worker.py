"""Unit tests for workers/classifier_worker.py, with fakes in place of Kafka, Postgres and the model."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from pipeline.classifier import Prediction
from pipeline.schemas import ClassifiedEvent, ComplaintMessage, FailedMessage, ReviewRequest
from workers import classifier_worker as worker

THRESHOLD = 0.30

COMPLAINT = ComplaintMessage(
    complaint_id="8123456",
    narrative="I was charged a late fee even though I paid on time.",
    source="replay",
    enqueued_at=datetime.now(timezone.utc),
)


class FakeMessage:
    def __init__(self, value: bytes):
        self._value = value

    def value(self):
        return self._value

    def key(self):
        return b"8123456"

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
        self.sent.append((topic, value))
        on_delivery(None, None)

    def flush(self, timeout):
        return 0

    def topics(self) -> list[str]:
        return [topic for topic, _ in self.sent]

    def last(self, topic: str) -> bytes:
        return [value for sent_topic, value in self.sent if sent_topic == topic][-1]


class FakeClassifier:
    """Predicts the same pair with the given confidence, and counts how often it was asked."""

    version = "classifier-v1"

    def __init__(self, confidence: float):
        self.confidence = confidence
        self.calls = 0

    def predict(self, narrative):
        self.calls += 1

        return Prediction(product="Credit card", issue="Fees or interest", confidence=self.confidence)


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


def run_handle(classifier, producer, value: bytes | None = None) -> str:
    message = FakeMessage(value if value is not None else COMPLAINT.model_dump_json().encode())

    return worker.handle(message, classifier, None, producer, THRESHOLD)


def test_confident_answer_is_saved_and_announced(db):
    producer = FakeProducer()

    outcome = run_handle(FakeClassifier(0.85), producer)

    assert outcome == "done"
    assert "8123456" in db.complaints
    result = db.results["8123456"]
    assert (result.product, result.issue, result.decided_by, result.status) == (
        "Credit card",
        "Fees or interest",
        "model",
        "done",
    )
    assert (result.confidence, result.model_version, result.review_reason) == (0.85, "classifier-v1", None)
    assert result.latency_ms >= 0
    assert producer.topics() == ["complaints.classified"]
    assert ClassifiedEvent.model_validate_json(producer.last("complaints.classified")).result == result


def test_unsure_answer_is_saved_and_sent_to_review(db):
    producer = FakeProducer()

    outcome = run_handle(FakeClassifier(0.21), producer)

    assert outcome == "review"
    result = db.results["8123456"]
    assert (result.status, result.review_reason) == ("needs_review", "low_confidence")
    assert producer.topics() == ["complaints.review", "complaints.classified"]
    review = ReviewRequest.model_validate_json(producer.last("complaints.review"))
    assert (review.narrative, review.product, review.confidence) == (COMPLAINT.narrative, "Credit card", 0.21)


def test_an_answer_at_the_threshold_is_kept(db):
    assert run_handle(FakeClassifier(THRESHOLD), FakeProducer()) == "done"


def test_repeated_message_is_announced_again_without_classifying(db):
    classifier = FakeClassifier(0.85)
    run_handle(classifier, FakeProducer())
    producer = FakeProducer()

    outcome = run_handle(classifier, producer)

    assert outcome == "repeat"
    assert classifier.calls == 1
    assert producer.topics() == ["complaints.classified"]


def test_invalid_message_goes_to_the_dead_letter_topic(db):
    producer = FakeProducer()

    outcome = run_handle(FakeClassifier(0.85), producer, value=b"not json")

    assert outcome == "dlq"
    assert db.results == {}
    failed = FailedMessage.model_validate_json(producer.last("complaints.dlq"))
    assert failed.retry.target_topic == "complaints.raw"
