"""Unit tests for workers/retry_worker.py, with fakes in place of Kafka."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from pipeline.kafka import ATTEMPT_HEADER
from pipeline.schemas import FailedMessage, RetryInfo
from workers import retry_worker as worker

ORIGINAL = {"schema_version": 1, "complaint_id": "8123456", "narrative": "Late fee charged."}
NOW = datetime(2026, 11, 20, 15, 0, tzinfo=timezone.utc)


class FakeMessage:
    def __init__(self, value: bytes, partition: int = 0, offset: int = 7):
        self._value = value
        self._partition = partition
        self._offset = offset

    def value(self):
        return self._value

    def key(self):
        return b"8123456"

    def topic(self):
        return "complaints.retry"

    def partition(self):
        return self._partition

    def offset(self):
        return self._offset


class FakeProducer:
    def __init__(self):
        self.sent = []

    def produce(self, topic, key, value, on_delivery, headers=None):
        self.sent.append((topic, key, value, headers))
        on_delivery(None, None)

    def flush(self, timeout):
        return 0


class FakeConsumer:
    """Records which partitions were paused, resumed and rewound."""

    def __init__(self):
        self.paused, self.resumed, self.seeks = [], [], []

    def pause(self, partitions):
        self.paused += [(p.topic, p.partition) for p in partitions]

    def resume(self, partitions):
        self.resumed += [(p.topic, p.partition) for p in partitions]

    def seek(self, partition):
        self.seeks.append((partition.topic, partition.partition, partition.offset))


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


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


def test_due_message_is_sent_back_unchanged_with_its_attempt_count(caplog):
    caplog.set_level("INFO")
    producer = FakeProducer()

    wait = worker.handle(retry_message(NOW - timedelta(seconds=1), attempt=2), producer, now=NOW)

    assert wait == 0
    [(topic, key, value, headers)] = producer.sent
    assert (topic, key) == ("complaints.raw", b"8123456")
    assert json.loads(value) == ORIGINAL
    assert headers == {ATTEMPT_HEADER: "2"}

    [record] = caplog.records
    assert (record.complaint_id, record.outcome, record.attempt) == ("8123456", "resent", 3)


def test_message_not_yet_due_reports_the_wait_and_sends_nothing():
    producer = FakeProducer()

    wait = worker.handle(retry_message(NOW + timedelta(seconds=30)), producer, now=NOW)

    assert wait == 30
    assert producer.sent == []


def test_invalid_retry_message_goes_to_the_dead_letter_topic():
    producer = FakeProducer()

    wait = worker.handle(FakeMessage(b"not json"), producer, now=NOW)

    assert wait == 0
    [(topic, _, value, _)] = producer.sent
    assert topic == "complaints.dlq"
    assert FailedMessage.model_validate_json(value).message == {"raw": "not json"}


def test_pause_stops_the_partition_and_rewinds_to_the_message():
    consumer, clock = FakeConsumer(), FakeClock()
    paused = worker.PausedPartitions(consumer, clock)

    paused.pause(FakeMessage(b"{}", partition=2, offset=41), seconds=30)

    assert consumer.paused == [("complaints.retry", 2)]
    assert consumer.seeks == [("complaints.retry", 2, 41)]


def test_partitions_resume_only_once_their_wait_is_over():
    consumer, clock = FakeConsumer(), FakeClock()
    paused = worker.PausedPartitions(consumer, clock)
    paused.pause(FakeMessage(b"{}", partition=0), seconds=5)
    paused.pause(FakeMessage(b"{}", partition=1), seconds=30)

    clock.now += 10
    paused.resume_due()
    assert consumer.resumed == [("complaints.retry", 0)]

    clock.now += 30
    paused.resume_due()
    assert consumer.resumed == [("complaints.retry", 0), ("complaints.retry", 1)]

    paused.resume_due()
    assert len(consumer.resumed) == 2
