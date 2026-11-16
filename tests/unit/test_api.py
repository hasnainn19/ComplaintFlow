"""Unit tests for api/main.py, with fakes in place of Kafka and Postgres."""

from __future__ import annotations

import psycopg
import pytest
from fastapi.testclient import TestClient

from api import main
from pipeline.schemas import ComplaintMessage

NARRATIVE = "I was charged a late fee even though I paid on time."


class FakeProducer:
    def __init__(self, kafka_up: bool = True):
        self.kafka_up = kafka_up
        self.sent = []

    def list_topics(self, timeout):
        if not self.kafka_up:
            raise RuntimeError("no broker answered")

    def produce(self, topic, key, value, on_delivery):
        self.sent.append((topic, key, value))
        on_delivery(None if self.kafka_up else "broker unavailable", None)

    def flush(self, timeout):
        return 0


class FakeApp:
    """What the tests can inspect after a request: the fake producer and the saved complaints."""

    def __init__(self, client: TestClient, producer: FakeProducer, saved: list):
        self.client = client
        self.producer = producer
        self.saved = saved


@pytest.fixture
def make_app(monkeypatch):
    """Build a test client with Postgres and Kafka each either up or down."""

    def build(postgres_up: bool = True, kafka_up: bool = True) -> FakeApp:
        producer = FakeProducer(kafka_up)
        saved = []

        def check_postgres():
            if not postgres_up:
                raise RuntimeError("connection refused")

        monkeypatch.setattr(main, "check_postgres", check_postgres)
        monkeypatch.setattr(main, "insert_complaint", lambda conn, complaint: saved.append(complaint))

        main.app.dependency_overrides[main.get_producer] = lambda: producer
        main.app.dependency_overrides[main.get_conn] = lambda: None

        return FakeApp(TestClient(main.app), producer, saved)

    yield build

    main.app.dependency_overrides.clear()


def test_health_is_ok_when_everything_is_up(make_app):
    response = make_app().client.get("/health")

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
def test_health_reports_what_is_down(make_app, postgres_up, kafka_up, expected):
    response = make_app(postgres_up, kafka_up).client.get("/health")

    assert response.status_code == 503
    assert response.json() == expected


def test_submit_saves_and_queues_the_complaint(make_app):
    app = make_app()

    response = app.client.post("/complaints", json={"narrative": NARRATIVE, "state": "DE"})

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "processing"
    assert body["complaint_id"].startswith("api-")

    [saved] = app.saved
    assert (saved.complaint_id, saved.source, saved.state) == (body["complaint_id"], "api", "DE")

    [(topic, key, value)] = app.producer.sent
    assert (topic, key) == ("complaints.raw", body["complaint_id"].encode())
    assert ComplaintMessage.model_validate_json(value).narrative == NARRATIVE


def test_each_submission_gets_its_own_id(make_app):
    app = make_app()

    first = app.client.post("/complaints", json={"narrative": NARRATIVE}).json()
    second = app.client.post("/complaints", json={"narrative": NARRATIVE}).json()

    assert first["complaint_id"] != second["complaint_id"]


@pytest.mark.parametrize(
    "body",
    [
        {},  # no narrative
        {"narrative": "too short"},
        {"narrative": " " * 50},  # blank once spaces are trimmed
        {"narrative": "x" * 10_001},
        {"narrative": NARRATIVE, "state": "Delaware"},
        {"narrative": NARRATIVE, "priority": "urgent"},  # unknown field
    ],
)
def test_submit_rejects_invalid_input(make_app, body):
    app = make_app()

    response = app.client.post("/complaints", json=body)

    assert response.status_code == 422
    assert app.saved == [] and app.producer.sent == []


def test_submit_returns_503_when_kafka_is_down(make_app):
    response = make_app(kafka_up=False).client.post("/complaints", json={"narrative": NARRATIVE})

    assert response.status_code == 503


def test_submit_returns_503_when_the_database_is_down(make_app, monkeypatch):
    app = make_app()
    del main.app.dependency_overrides[main.get_conn]

    def refuse(settings):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(main, "connect", refuse)

    response = app.client.post("/complaints", json={"narrative": NARRATIVE})

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
