"""Shared setup for integration tests: throwaway PostgreSQL and Kafka containers.

Each container is started once for the whole test run and shared by every test
that asks for it, because starting Kafka takes several seconds.
"""

import os

# Testcontainers' cleanup container ("Ryuk") cannot be reached on Docker Desktop for Windows.
# The fixtures below stop their own containers when the run finishes, so it is not needed.
# This must run before testcontainers is imported, which is why it lives in conftest.py.
os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")

from pathlib import Path  # noqa: E402

import psycopg  # noqa: E402
import pytest  # noqa: E402
from testcontainers.community.kafka import KafkaContainer  # noqa: E402
from testcontainers.community.postgres import PostgresContainer  # noqa: E402

from scripts.create_topics import create_topics  # noqa: E402

MIGRATION = Path(__file__).parents[2] / "migrations" / "001_init.sql"


@pytest.fixture(scope="session")
def database_url():
    """Start a PostgreSQL with the same image as docker-compose.yml and load the schema."""

    with PostgresContainer("pgvector/pgvector:0.8.2-pg18", driver=None) as postgres:
        url = postgres.get_connection_url()

        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(MIGRATION.read_text())

        yield url


@pytest.fixture(scope="session")
def kafka_bootstrap():
    """Start a single Kafka broker and create the pipeline's topics.

    Testcontainers' Kafka support is built around Confluent's Kafka image, so it is
    used here instead of the apache/kafka image in docker-compose.yml. Both run
    the same Kafka protocol.
    """

    kafka = KafkaContainer("confluentinc/cp-kafka:7.6.0").with_kraft()

    # Allow extra time: the first run also has to download the image
    kafka.start(timeout=120)

    try:
        bootstrap = kafka.get_bootstrap_server()
        create_topics(bootstrap)
        yield bootstrap
    finally:
        kafka.stop()
