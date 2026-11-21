"""Unit tests for pipeline/kafka.py, using a fake producer instead of a real Kafka broker."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from pipeline.config import Settings
from pipeline.kafka import (
    ALL_TOPICS,
    ATTEMPT_HEADER,
    KafkaDeliveryError,
    decode,
    failed_attempts,
    message_key,
    resend,
    retry_later,
    send,
)
from pipeline.schemas import ComplaintMessage, FailedMessage, RetryInfo

COMPLAINT = ComplaintMessage(
    complaint_id="8123456",
    narrative="I was charged a late fee even though I paid on time.",
    source="replay",
    enqueued_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
)


class FakeProducer:
    """Records produced messages and reports delivery the way the real client does."""

    def __init__(self, delivery_error=None, unflushed: int = 0):
        self.sent = []
        self.delivery_error = delivery_error
        self.unflushed = unflushed

    def produce(self, topic, key, value, on_delivery, headers=None):
        self.sent.append((topic, key, value))
        self.headers = headers
        on_delivery(self.delivery_error, None)

    def flush(self, timeout):
        return self.unflushed


class FakeMessage:
    def __init__(self, value: bytes, headers=None):
        self._value = value
        self._headers = headers

    def value(self) -> bytes:
        return self._value

    def key(self) -> bytes:
        return b"8123456"

    def topic(self) -> str:
        return "complaints.raw"

    def headers(self):
        return self._headers


def test_send_encodes_key_and_json_value():
    producer = FakeProducer()

    send(producer, "complaints.raw", COMPLAINT.complaint_id, COMPLAINT)

    topic, key, value = producer.sent[0]
    assert topic == "complaints.raw"
    assert key == b"8123456"
    assert ComplaintMessage.model_validate_json(value) == COMPLAINT


def test_send_raises_when_kafka_reports_an_error():
    producer = FakeProducer(delivery_error="broker unavailable")

    with pytest.raises(KafkaDeliveryError, match="broker unavailable"):
        send(producer, "complaints.raw", "1", COMPLAINT)


def test_send_raises_when_delivery_times_out():
    producer = FakeProducer(unflushed=1)

    with pytest.raises(KafkaDeliveryError, match="Timed out"):
        send(producer, "complaints.raw", "1", COMPLAINT, timeout=0.1)


def test_decode_parses_a_valid_message():
    message = FakeMessage(COMPLAINT.model_dump_json().encode("utf-8"))

    assert decode(message, ComplaintMessage) == COMPLAINT


def test_decode_rejects_an_invalid_message():
    with pytest.raises(ValidationError):
        decode(FakeMessage(b'{"complaint_id": "1"}'), ComplaintMessage)


def test_there_are_five_distinct_topics():
    assert len(set(ALL_TOPICS)) == 5


def test_failed_attempts_reads_the_header():
    assert failed_attempts(FakeMessage(b"{}")) == 0
    assert failed_attempts(FakeMessage(b"{}", headers=[(ATTEMPT_HEADER, b"2")])) == 2


RETRY_SETTINGS = Settings(max_retry_attempts=3, retry_delays_seconds="5,30,120")


@pytest.mark.parametrize(("previous_failures", "attempt", "delay"), [(0, 1, 5), (1, 2, 30), (2, 3, 120)])
def test_retry_later_waits_longer_each_attempt(previous_failures, attempt, delay):
    producer = FakeProducer()
    headers = [(ATTEMPT_HEADER, str(previous_failures).encode())] if previous_failures else None
    message = FakeMessage(COMPLAINT.model_dump_json().encode(), headers)

    before = datetime.now(timezone.utc)
    topic = retry_later(producer, message, "OperationalError: database down", RETRY_SETTINGS)

    assert topic == "complaints.retry"
    [(sent_topic, key, value)] = producer.sent
    assert (sent_topic, key) == ("complaints.retry", b"8123456")

    failed = FailedMessage.model_validate_json(value)
    assert failed.retry.attempt == attempt
    assert failed.retry.target_topic == "complaints.raw"
    assert failed.retry.not_before >= before + timedelta(seconds=delay)
    assert ComplaintMessage.model_validate(failed.message) == COMPLAINT


def test_retry_later_dead_letters_after_the_last_attempt():
    producer = FakeProducer()
    message = FakeMessage(COMPLAINT.model_dump_json().encode(), [(ATTEMPT_HEADER, b"3")])

    topic = retry_later(producer, message, "OperationalError: database down", RETRY_SETTINGS)

    assert topic == "complaints.dlq"
    failed = FailedMessage.model_validate_json(producer.sent[0][2])
    assert failed.retry.attempt == 4
    assert failed.retry.last_error == "OperationalError: database down"



def test_resend_sends_the_original_back_with_its_attempt_count():
    producer = FakeProducer()
    original = {"complaint_id": "1", "narrative": "text"}
    failed = FailedMessage(
        message=original,
        retry=RetryInfo(
            attempt=2,
            target_topic="complaints.raw",
            last_error="OperationalError: database down",
            not_before=datetime.now(timezone.utc),
        ),
    )

    resend(producer, "1", failed)

    topic, key, value = producer.sent[0]
    assert (topic, key) == ("complaints.raw", b"1")
    assert json.loads(value) == original
    assert producer.headers == {ATTEMPT_HEADER: "2"}


def test_message_key_is_the_key_as_text():
    assert message_key(FakeMessage(b"{}")) == "8123456"
