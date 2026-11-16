"""Send failed messages back for another try once their wait is over.

Usage (from the project root, with Docker running):
    uv run python -m workers.retry_worker

Reads complaints.retry and, once each message's not_before time has passed,
sends the original message back to the topic it failed on. Stop it with Ctrl+C;
it finishes the current message first.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone

from confluent_kafka import Consumer, KafkaException, Message, Producer, TopicPartition
from pydantic import ValidationError

from pipeline.config import get_settings
from pipeline.kafka import (
    TOPIC_RETRY,
    commit,
    dead_letter,
    decode,
    make_consumer,
    make_producer,
    message_key,
    resend,
    rewind,
)
from pipeline.logs import log_processed, setup_logging
from pipeline.schemas import FailedMessage
from pipeline.shutdown import StopRequest

GROUP_ID = "retry-worker"

log = logging.getLogger("retry_worker")


def handle(message: Message, producer: Producer, now: datetime | None = None) -> float:
    """Send the original back to the topic it failed on, if it is due.

    Returns 0 once the message is dealt with (resent, or dead-lettered if invalid),
    or the number of seconds left to wait if it is not due yet. Tests pass a
    later `now` to skip the wait.
    """

    started = time.monotonic()

    try:
        failed = decode(message, FailedMessage)
    except ValidationError as error:
        dead_letter(producer, message, f"Invalid retry message: {error}")
        log_processed(log, message_key(message), "dlq", started, attempt=None)
        return 0.0

    now = now or datetime.now(timezone.utc)
    wait = (failed.retry.not_before - now).total_seconds()
    if wait > 0:
        return wait

    key = message_key(message)
    resend(producer, key, failed)

    # The attempt logged is the one this resend starts
    log_processed(log, key, "resent", started, attempt=failed.retry.attempt + 1)
    return 0.0


class PausedPartitions:
    """Partitions whose next message is not due yet, and when to start reading each again.

    Messages in a partition must be handled in order, so a message that has to
    wait holds up the ones behind it. Pausing only its partition lets the worker
    keep handling messages in the other partitions meanwhile.
    """

    def __init__(self, consumer: Consumer, clock: Callable[[], float] = time.monotonic):
        self.consumer = consumer
        self.clock = clock
        self.resume_at: dict[tuple[str, int], float] = {}

    def pause(self, message: Message, seconds: float) -> None:
        """Stop reading this message's partition, and read this message again when it resumes."""

        partition = TopicPartition(message.topic(), message.partition())
        self.consumer.pause([partition])

        # poll() has already moved past this message, so move back to it
        rewind(self.consumer, message)

        self.resume_at[(message.topic(), message.partition())] = self.clock() + seconds

    def resume_due(self) -> None:
        """Start reading again every partition whose wait is over."""

        now = self.clock()

        for (topic, number), at in list(self.resume_at.items()):
            if now < at:
                continue

            del self.resume_at[(topic, number)]
            try:
                self.consumer.resume([TopicPartition(topic, number)])
            except KafkaException:
                # The partition was handed to another worker while paused; it reads it from there
                log.info("Partition %s-%s is no longer assigned to this worker", topic, number)


def run() -> None:
    producer = make_producer()
    consumer = make_consumer(GROUP_ID, [TOPIC_RETRY])
    paused = PausedPartitions(consumer)
    log.info("Waiting for messages on %s", TOPIC_RETRY)

    stop = StopRequest()

    try:
        while not stop.requested:
            paused.resume_due()

            message = consumer.poll(1.0)
            if message is None:
                continue

            if message.error():
                log.error("Kafka error: %s", message.error())
                continue

            try:
                wait = handle(message, producer)
            except Exception:
                # Usually Kafka refusing the resend; keep the message and try again shortly
                log.exception("Failed at offset %s, trying again shortly", message.offset())
                paused.pause(message, 5)
                continue

            if wait > 0:
                paused.pause(message, wait)
                continue

            commit(consumer, message)

    except KeyboardInterrupt:
        # Asked to stop a second time: the current message is left uncommitted and read again later
        log.info("Stopping immediately")

    finally:
        consumer.close()
        producer.flush(10)
        log.info("Stopped")


def main() -> None:
    setup_logging(GROUP_ID, get_settings().log_format)
    run()


if __name__ == "__main__":
    main()
