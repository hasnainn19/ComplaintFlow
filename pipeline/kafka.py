"""Topic names and small helpers for sending and receiving Kafka messages."""

from __future__ import annotations

from typing import TypeVar

from confluent_kafka import Consumer, Message, Producer
from pydantic import BaseModel

from pipeline.config import Settings, get_settings

TOPIC_RAW = "complaints.raw"
TOPIC_NEEDS_LLM = "complaints.needs_llm"
TOPIC_REVIEW = "complaints.review"
TOPIC_CLASSIFIED = "complaints.classified"
TOPIC_RETRY = "complaints.retry"
TOPIC_DLQ = "complaints.dlq"

ALL_TOPICS = [TOPIC_RAW, TOPIC_NEEDS_LLM, TOPIC_REVIEW, TOPIC_CLASSIFIED, TOPIC_RETRY, TOPIC_DLQ]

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

    errors = []

    def on_delivery(error, _message) -> None:
        if error is not None:
            errors.append(error)

    producer.produce(
        topic,
        key=key.encode("utf-8"),
        value=message.model_dump_json().encode("utf-8"),
        on_delivery=on_delivery,
    )

    if producer.flush(timeout) > 0:
        raise KafkaDeliveryError(f"Timed out after {timeout}s sending to {topic}")

    if errors:
        raise KafkaDeliveryError(f"Failed to send to {topic}: {errors[0]}")


def decode(message: Message, model: type[M]) -> M:
    """Parse a received message's value into the given schema; raises pydantic.ValidationError if invalid."""

    return model.model_validate_json(message.value())


def commit(consumer: Consumer, message: Message) -> None:
    """Mark this message as processed. Synchronous, so a crash right after cannot lose the commit."""

    consumer.commit(message=message, asynchronous=False)
