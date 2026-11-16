"""Unit tests for workers/retry_worker.py, with fakes in place of Kafka."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from pipeline.kafka import ATTEMPT_HEADER
from pipeline.schemas import FailedMessage, RetryInfo
from workers import retry_worker as worker

ORIGINAL = {"schema_version": 1, "complaint_id": "8123456", "narrative": "Late fee charged."}


class FakeMessage:
    def __init__(self, value: bytes):
        self._value = value

    def value(self):
        return self._value

    def key(self):
        return b"8123456"

    def topic(self):
        return "complaints.retry"

    def offset(self):
        return 7


class FakeProducer:
    def __init__(self):
        self.sent = []

    def produce(self, topic, key, value, on_delivery, headers=None):
        self.sent.append((topic, key, value, headers))
        on_delivery(None, None)

    def flush(self, timeout):
        return 0


def retry_message(not_before: datetime, attempt: int = 2) -> FakeMessage:
    failed = FailedMessage(
        message=ORIGINAL,
        retry=RetryInfo(
            attempt=attempt,
            target_topic="complaints.raw",
            last_error="OperationalError: database down",
            not_before=not_before,
        ),
    )

    return FakeMessage(failed.model_dump_json().encode())


def test_due_message_is_sent_back_unchanged_with_its_attempt_count():
    producer = FakeProducer()
    waits = []

    past = datetime.now(timezone.utc) - timedelta(seconds=1)
    worker.handle(retry_message(past, attempt=2), producer, sleep=waits.append)

    assert waits == []
    [(topic, key, value, headers)] = producer.sent
    assert (topic, key) == ("complaints.raw", b"8123456")
    assert json.loads(value) == ORIGINAL
    assert headers == {ATTEMPT_HEADER: "2"}


def test_message_waits_until_it_is_due():
    producer = FakeProducer()
    waits = []

    future = datetime.now(timezone.utc) + timedelta(seconds=30)
    worker.handle(retry_message(future), producer, sleep=waits.append)

    [wait] = waits
    assert 29 < wait <= 30
    assert len(producer.sent) == 1


def test_invalid_retry_message_goes_to_the_dead_letter_topic():
    producer = FakeProducer()

    worker.handle(FakeMessage(b"not json"), producer, sleep=pytest.fail)

    [(topic, _, value, _)] = producer.sent
    assert topic == "complaints.dlq"
    assert FailedMessage.model_validate_json(value).message == {"raw": "not json"}
