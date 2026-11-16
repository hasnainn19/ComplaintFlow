"""Create the pipeline's Kafka topics. Safe to run again: existing topics are left as they are.

Usage (from the project root, with Kafka running):
    uv run python -m scripts.create_topics
"""

from __future__ import annotations

from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient, NewTopic

from pipeline.config import get_settings
from pipeline.kafka import ALL_TOPICS

PARTITIONS = 3  # the most workers that can share one topic at once
REPLICATION_FACTOR = 1  # a single local broker can only hold one copy


def create_topics(bootstrap_servers: str) -> dict[str, bool]:
    """Create any missing topics. Returns each topic's name and whether it was newly created."""

    admin = AdminClient({"bootstrap.servers": bootstrap_servers})

    new_topics = [
        NewTopic(name, num_partitions=PARTITIONS, replication_factor=REPLICATION_FACTOR)
        for name in ALL_TOPICS
    ]
    results = admin.create_topics(new_topics)

    created = {}
    for name, future in results.items():
        try:
            future.result()
            created[name] = True
        except KafkaException as error:
            if error.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
                raise
            created[name] = False

    return created


def main() -> None:
    for name, created in create_topics(get_settings().kafka_bootstrap_servers).items():
        print(f"{'Created' if created else 'Exists':<8} {name}")


if __name__ == "__main__":
    main()
