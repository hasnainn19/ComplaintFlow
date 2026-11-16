"""Unit tests for api/main.py, with fakes in place of Kafka and Postgres."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from api import main


class FakeProducer:
    def __init__(self, kafka_up: bool = True):
        self.kafka_up = kafka_up

    def list_topics(self, timeout):
        if not self.kafka_up:
            raise RuntimeError("no broker answered")


@pytest.fixture
def make_client(monkeypatch):
    """Build a test client with Postgres and Kafka each either up or down."""

    def build(postgres_up: bool = True, kafka_up: bool = True) -> TestClient:
        def check_postgres():
            if not postgres_up:
                raise RuntimeError("connection refused")

        monkeypatch.setattr(main, "check_postgres", check_postgres)
        main.app.dependency_overrides[main.get_producer] = lambda: FakeProducer(kafka_up)

        return TestClient(main.app)

    yield build

    main.app.dependency_overrides.clear()


def test_health_is_ok_when_everything_is_up(make_client):
    response = make_client().get("/health")

    assert response.status_code == 200
    assert response.json() == {"postgres": "ok", "kafka": "ok"}


@pytest.mark.parametrize(
    ("postgres_up", "kafka_up", "expected"),
    [
        (False, True, {"postgres": "unavailable", "kafka": "ok"}),
        (True, False, {"postgres": "ok", "kafka": "unavailable"}),
        (False, False, {"postgres": "unavailable", "kafka": "unavailable"}),
    ],
)
def test_health_reports_what_is_down(make_client, postgres_up, kafka_up, expected):
    response = make_client(postgres_up, kafka_up).get("/health")

    assert response.status_code == 503
    assert response.json() == expected
