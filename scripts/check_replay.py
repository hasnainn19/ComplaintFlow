"""Check that every replayed complaint has been dealt with.

Usage (from the project root, with Docker running):
    uv run python -m scripts.check_replay

Each complaint saved by scripts/replay.py should either have a result in the
database or be waiting on complaints.needs_llm for the LLM. Lists any complaint
that is in neither, and exits with status 1 if there are some.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from uuid import uuid4

from confluent_kafka import OFFSET_BEGINNING, Consumer, TopicPartition

from pipeline.config import get_settings
from pipeline.db import connect
from pipeline.kafka import TOPIC_NEEDS_LLM


@dataclass
class Report:
    replayed: int
    with_result: int
    waiting: int
    lost: list[str]
    both: list[str]


def reconcile(replayed: set[str], with_result: set[str], waiting: set[str]) -> Report:
    """Compare what was replayed with where each complaint ended up."""

    return Report(
        replayed=len(replayed),
        with_result=len(replayed & with_result),
        waiting=len(replayed & waiting),
        lost=sorted(replayed - with_result - waiting),
        # A complaint is either kept by the baseline or sent to the LLM, never both
        both=sorted(replayed & with_result & waiting),
    )


def keys_on_topic(bootstrap_servers: str, topic: str) -> set[str]:
    """Read every message key currently on the topic, without affecting any worker's position."""

    # A throwaway consumer group that reads from the start and never commits
    consumer = Consumer(
        {
            "bootstrap.servers": bootstrap_servers,
            "group.id": f"check-replay-{uuid4().hex}",
            "enable.auto.commit": False,
        }
    )

    try:
        partitions = consumer.list_topics(topic, timeout=10).topics[topic].partitions
        ends = {
            p: consumer.get_watermark_offsets(TopicPartition(topic, p), timeout=10)[1]
            for p in partitions
        }

        # Partitions that already have messages still to read
        remaining = {p for p, end in ends.items() if end > 0}
        consumer.assign([TopicPartition(topic, p, OFFSET_BEGINNING) for p in remaining])

        keys = set()
        while remaining:
            message = consumer.poll(5.0)
            if message is None:
                break
            if message.error():
                continue

            keys.add(message.key().decode("utf-8"))
            if message.offset() >= ends[message.partition()] - 1:
                remaining.discard(message.partition())

        return keys

    finally:
        consumer.close()


def main() -> None:
    settings = get_settings()

    with connect(settings) as conn:
        replayed = {
            row["complaint_id"]
            for row in conn.execute("SELECT complaint_id FROM complaints WHERE source = 'replay'")
        }
        with_result = {
            row["complaint_id"]
            for row in conn.execute(
                "SELECT r.complaint_id FROM results r "
                "JOIN complaints c USING (complaint_id) WHERE c.source = 'replay'"
            )
        }

    waiting = keys_on_topic(settings.kafka_bootstrap_servers, TOPIC_NEEDS_LLM)
    report = reconcile(replayed, with_result, waiting)

    print(f"Replayed complaints:      {report.replayed:,}")
    print(f"  with a result:          {report.with_result:,}")
    print(f"  waiting for the LLM:    {report.waiting:,}")
    print(f"  in neither (lost):      {len(report.lost):,}")
    if report.both:
        print(f"  in both (unexpected):   {len(report.both):,}")

    for complaint_id in report.lost[:20]:
        print(f"    lost: {complaint_id}")

    if report.lost:
        sys.exit(1)


if __name__ == "__main__":
    main()
