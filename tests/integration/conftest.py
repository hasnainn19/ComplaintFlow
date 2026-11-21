"""Shared setup for integration tests: throwaway PostgreSQL and Kafka containers.

Each container is started once for the whole test run and shared by every test
that asks for it, because starting Kafka takes several seconds.
"""

import os

# Testcontainers' cleanup container ("Ryuk") cannot be reached on Docker Desktop for Windows.
# The fixtures below stop their own containers when the run finishes, so it is not needed.
# This must run before testcontainers is imported, which is why it lives in conftest.py.
os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")

import time
from pathlib import Path

import psycopg
import pytest
from confluent_kafka import KafkaException
from confluent_kafka.admin import AdminClient
from testcontainers.core.container import DockerContainer
from testcontainers.community.postgres import PostgresContainer

from pipeline import db
from pipeline.config import Settings
from scripts.create_topics import create_topics

MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"

# A fixed port, different from docker-compose's 9092 so both can run at once
TEST_KAFKA_PORT = 19092


@pytest.fixture(scope="session")
def database_url():
    """Start a PostgreSQL with the same image as docker-compose.yml and run every migration in order."""

    with PostgresContainer("pgvector/pgvector:0.8.2-pg18", driver=None) as postgres:
        url = postgres.get_connection_url()

        with psycopg.connect(url, autocommit=True) as conn:
            for migration in sorted(MIGRATIONS_DIR.glob("*.sql")):
                conn.execute(migration.read_text())

        yield url


@pytest.fixture
def conn(database_url):
    """A connection to the test database; every table is emptied after each test."""

    with db.connect(Settings(_env_file=None, database_url=database_url)) as connection:
        yield connection

        connection.execute("TRUNCATE reviews, results, enrichments, complaints, training_examples")


@pytest.fixture(scope="session")
def kafka_bootstrap():
    """Start a single Kafka broker (same image as docker-compose.yml) and create the topics.

    Kafka has to tell clients which address to connect back to, so the host port
    must be known before the broker starts. A fixed port makes that simple; a
    random one would have to be looked up after starting, which is unreliable on
    Docker Desktop for Windows.
    """

    address = f"localhost:{TEST_KAFKA_PORT}"

    kafka = (
        DockerContainer("apache/kafka:4.4.0")
        .with_bind_ports(TEST_KAFKA_PORT, TEST_KAFKA_PORT)
        .with_envs(
            # Single node acting as both broker and controller, as in docker-compose.yml
            KAFKA_NODE_ID="1",
            KAFKA_PROCESS_ROLES="broker,controller",
            KAFKA_CONTROLLER_LISTENER_NAMES="CONTROLLER",
            KAFKA_CONTROLLER_QUORUM_VOTERS="1@localhost:9091",
            KAFKA_LISTENERS=f"CONTROLLER://localhost:9091,HOST://0.0.0.0:{TEST_KAFKA_PORT}",
            KAFKA_ADVERTISED_LISTENERS=f"HOST://{address}",
            KAFKA_LISTENER_SECURITY_PROTOCOL_MAP="CONTROLLER:PLAINTEXT,HOST:PLAINTEXT",
            KAFKA_INTER_BROKER_LISTENER_NAME="HOST",
            KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR="1",
            KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR="1",
            KAFKA_TRANSACTION_STATE_LOG_MIN_ISR="1",
            KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS="0",
            KAFKA_AUTO_CREATE_TOPICS_ENABLE="false",
        )
    )

    with kafka:
        wait_for_kafka(address)
        create_topics(address)
        yield address


def wait_for_kafka(address: str, timeout: float = 120.0) -> None:
    """Keep asking the broker for its topics until it answers; the first run also downloads the image."""

    admin = AdminClient({"bootstrap.servers": address})
    deadline = time.monotonic() + timeout

    while True:
        try:
            admin.list_topics(timeout=2)
            return
        except KafkaException:
            if time.monotonic() > deadline:
                raise
            time.sleep(1)


@pytest.fixture(scope="session")
def settings(database_url, kafka_bootstrap) -> Settings:
    """Settings pointing at the test containers, for code that needs both Postgres and Kafka.

    Asking for this starts Kafka, so tests that only use the database ask for `conn` instead.
    """

    return Settings(
        _env_file=None, database_url=database_url, kafka_bootstrap_servers=kafka_bootstrap
    )
