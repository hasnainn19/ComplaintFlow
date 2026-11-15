"""Unit tests for pipeline/kafka.py, using a fake producer instead of a real Kafka broker."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from pipeline.kafka import ALL_TOPICS, KafkaDeliveryError, decode, send
from pipeline.schemas import ComplaintMessage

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

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, value))
        on_delivery(self.delivery_error, None)

    def flush(self, timeout):
        return self.unflushed


class FakeMessage:
    def __init__(self, value: bytes):
        self._value = value

    def value(self) -> bytes:
        return self._value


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


def test_there_are_six_distinct_topics():
    assert len(set(ALL_TOPICS)) == 6
