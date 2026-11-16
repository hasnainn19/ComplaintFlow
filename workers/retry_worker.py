"""Send failed messages back for another try once their wait is over.

Usage (from the project root, with Docker running):
    uv run python -m workers.retry_worker

Reads complaints.retry, waits until each message's not_before time, then sends
the original message back to the topic it failed on. Stop it with Ctrl+C.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone

from confluent_kafka import Message, Producer
from pydantic import ValidationError

from pipeline.kafka import (
    ATTEMPT_HEADER,
    TOPIC_RETRY,
    commit,
    dead_letter,
    decode,
    make_consumer,
    make_producer,
    rewind,
    send,
)
from pipeline.schemas import FailedMessage

GROUP_ID = "retry-worker"

log = logging.getLogger("retry_worker")


def handle(message: Message, producer: Producer, sleep: Callable[[float], None] = time.sleep) -> None:
    """Wait until the message is due, then send the original back to the topic it failed on.

    Messages are handled in order, so a long wait holds up the ones behind it on
    the same partition. With waits of at most a couple of minutes that is fine.
    """

    try:
        failed = decode(message, FailedMessage)
    except ValidationError as error:
        dead_letter(producer, message, f"Invalid retry message: {error}")
        log.warning("Sent invalid message at offset %s to the dead-letter topic", message.offset())
        return

    wait = (failed.retry.not_before - datetime.now(timezone.utc)).total_seconds()
    if wait > 0:
        sleep(wait)

    key = message.key().decode("utf-8") if message.key() else ""

    # The header tells the receiving worker how many times this message has already
    # failed, so its next failure waits longer or goes to the dead-letter topic
    headers = {ATTEMPT_HEADER: str(failed.retry.attempt)}
    send(producer, failed.retry.target_topic, key, failed.message, headers=headers)

    log.info("Resent %s to %s (attempt %s)", key, failed.retry.target_topic, failed.retry.attempt + 1)


def run() -> None:
    producer = make_producer()
    consumer = make_consumer(GROUP_ID, [TOPIC_RETRY])
    log.info("Waiting for messages on %s", TOPIC_RETRY)

    try:
        while True:
            message = consumer.poll(1.0)
            if message is None:
                continue

            if message.error():
                log.error("Kafka error: %s", message.error())
                continue

            try:
                handle(message, producer)
            except Exception:
                # Usually Kafka refusing the resend; keep the message and try again shortly
                log.exception("Failed at offset %s, trying again shortly", message.offset())
                rewind(consumer, message)
                time.sleep(5)
                continue

            commit(consumer, message)

    except KeyboardInterrupt:
        log.info("Stopping")

    finally:
        consumer.close()
        producer.flush(10)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()


if __name__ == "__main__":
    main()
