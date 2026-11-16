"""Topic names and small helpers for sending and receiving Kafka messages."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any, TypeVar

from confluent_kafka import Consumer, Message, Producer, TopicPartition
from pydantic import BaseModel

from pipeline.config import Settings, get_settings
from pipeline.schemas import FailedMessage, RetryInfo

TOPIC_RAW = "complaints.raw"
TOPIC_NEEDS_LLM = "complaints.needs_llm"
TOPIC_REVIEW = "complaints.review"
TOPIC_CLASSIFIED = "complaints.classified"
TOPIC_RETRY = "complaints.retry"
TOPIC_DLQ = "complaints.dlq"

ALL_TOPICS = [TOPIC_RAW, TOPIC_NEEDS_LLM, TOPIC_REVIEW, TOPIC_CLASSIFIED, TOPIC_RETRY, TOPIC_DLQ]

# How many times a message has already failed. Kept in a Kafka header (metadata sent
# alongside the message) rather than in the message itself, so a retried complaint
# is byte-for-byte the same message the worker originally received.
ATTEMPT_HEADER = "retry-attempt"

M = TypeVar("M", bound=BaseModel)


class KafkaDeliveryError(RuntimeError):
    """Kafka did not confirm that a message was stored."""


def make_producer(settings: Settings | None = None) -> Producer:
    settings = settings or get_settings()

    return Producer(
        {
            "bootstrap.servers": settings.kafka_bootstrap_servers,
            # Retries inside the client can never write the same message twice
            "enable.idempotence": True,
            "acks": "all",
        }
    )


def make_consumer(group_id: str, topics: list[str], settings: Settings | None = None) -> Consumer:
    """Create a consumer that only commits when told to, starting from the oldest unread message."""

    settings = settings or get_settings()

    consumer = Consumer(
        {
            "bootstrap.servers": settings.kafka_bootstrap_servers,
            "group.id": group_id,
            "enable.auto.commit": False,
            "auto.offset.reset": "earliest",
        }
    )
    consumer.subscribe(topics)

    return consumer


def send(producer: Producer, topic: str, key: str, message: BaseModel, timeout: float = 10.0) -> None:
    """Send one message and wait until Kafka confirms it was stored.

    Waiting makes each send slower, but a worker can then safely commit its own
    offset knowing every follow-up message really arrived.
    """

    produce_and_wait(producer, topic, key, message.model_dump_json().encode("utf-8"), timeout)


def resend(producer: Producer, key: str, failed: FailedMessage, timeout: float = 10.0) -> None:
    """Send a failed message's original back to the topic it failed on, exactly as it was.

    The original is kept as a plain dict, so it is not checked against a schema
    here. That is safe because only messages that passed validation are retried;
    invalid ones go straight to the dead-letter topic.
    """

    # The header tells the receiving worker how many times this message has already
    # failed, so its next failure waits longer or goes to the dead-letter topic
    headers = {ATTEMPT_HEADER: str(failed.retry.attempt)}
    value = json.dumps(failed.message).encode("utf-8")

    produce_and_wait(producer, failed.retry.target_topic, key, value, timeout, headers)


def produce_and_wait(
    producer: Producer,
    topic: str,
    key: str,
    value: bytes,
    timeout: float,
    headers: dict[str, str] | None = None,
) -> None:
    """Low-level send shared by send() and resend(); use those instead."""

    errors = []

    def on_delivery(error, _message) -> None:
        if error is not None:
            errors.append(error)

    # Only pass headers when there are some
    extra = {"headers": headers} if headers else {}

    producer.produce(topic, key=key.encode("utf-8"), value=value, on_delivery=on_delivery, **extra)

    if producer.flush(timeout) > 0:
        raise KafkaDeliveryError(f"Timed out after {timeout}s sending to {topic}")

    if errors:
        raise KafkaDeliveryError(f"Failed to send to {topic}: {errors[0]}")


def message_key(message: Message) -> str:
    """The message's key as text: the complaint ID, or "" if it has none."""

    return message.key().decode("utf-8") if message.key() else ""


def decode(message: Message, model: type[M]) -> M:
    """Parse a received message's value into the given schema; raises pydantic.ValidationError if invalid."""

    return model.model_validate_json(message.value())


def commit(consumer: Consumer, message: Message) -> None:
    """Mark this message as processed. Synchronous, so a crash right after cannot lose the commit."""

    consumer.commit(message=message, asynchronous=False)


def original_payload(message: Message) -> dict[str, Any]:
    """The received message as a dict, or its raw text if it is not a JSON object."""

    text = message.value().decode("utf-8", errors="replace")

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return {"raw": text}

    return payload if isinstance(payload, dict) else {"raw": text}


def dead_letter(producer: Producer, message: Message, error: str, attempt: int = 1) -> None:
    """Park a message that cannot be processed on the dead-letter topic, with the reason."""

    key = message_key(message)

    failed = FailedMessage(
        message=original_payload(message),
        retry=RetryInfo(
            attempt=attempt,
            target_topic=message.topic(),
            last_error=error,
            not_before=datetime.now(timezone.utc),
        ),
    )

    send(producer, TOPIC_DLQ, key, failed)


def rewind(consumer: Consumer, message: Message) -> None:
    """Make the consumer read this message again on its next poll.

    Needed when a message is left uncommitted: poll() has already moved past it,
    and without rewinding the next commit would mark it as done too.
    """

    consumer.seek(TopicPartition(message.topic(), message.partition(), message.offset()))


def failed_attempts(message: Message) -> int:
    """How many times this message has failed before; 0 for a message that has never been retried."""

    # headers() is None, or a list of (name, bytes) pairs
    for name, value in message.headers() or []:
        if name == ATTEMPT_HEADER:
            return int(value)

    return 0


def retry_later(
    producer: Producer, message: Message, error: str, settings: Settings | None = None
) -> str:
    """Schedule a failed message to be tried again after a delay, or dead-letter it if it keeps failing.

    With the default settings a message is retried after 5s, 30s and 120s, and
    goes to the dead-letter topic if it fails a fourth time. Returns the topic
    the message was sent to.
    """

    settings = settings or get_settings()
    attempt = failed_attempts(message) + 1

    if attempt > settings.max_retry_attempts:
        dead_letter(producer, message, error, attempt)
        return TOPIC_DLQ

    delay = settings.retry_delays[attempt - 1]
    key = message_key(message)

    failed = FailedMessage(
        message=original_payload(message),
        retry=RetryInfo(
            attempt=attempt,
            target_topic=message.topic(),
            last_error=error,
            not_before=datetime.now(timezone.utc) + timedelta(seconds=delay),
        ),
    )

    send(producer, TOPIC_RETRY, key, failed)
    return TOPIC_RETRY
