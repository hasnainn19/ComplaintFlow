"""Unit tests for api/main.py, with fakes in place of Kafka and Postgres."""

from __future__ import annotations

from datetime import date, datetime, timezone

import psycopg
import pytest
from fastapi.testclient import TestClient

from api import main
from pipeline.config import Settings
from pipeline.db import ComplaintView
from pipeline.schemas import ComplaintMessage, EnrichmentRecord, ResultRecord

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
    """The test client plus the fakes behind it, so tests can set up and inspect data."""

    def __init__(self, client: TestClient, producer: FakeProducer, saved: list):
        self.client = client
        self.producer = producer
        self.saved = saved
        self.complaints = {}
        self.results = {}
        self.enrichments = {}
        self.recent = []
        self.stats = {}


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

        app = FakeApp(TestClient(main.app), producer, saved)
        monkeypatch.setattr(main, "get_complaint", lambda conn, cid: app.complaints.get(cid))
        monkeypatch.setattr(main, "get_result", lambda conn, cid: app.results.get(cid))
        monkeypatch.setattr(main, "get_enrichment", lambda conn, cid: app.enrichments.get(cid))
        monkeypatch.setattr(main, "recent_complaints", lambda conn, limit: app.recent[:limit])
        monkeypatch.setattr(main, "pipeline_stats", lambda conn: app.stats)

        return app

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
    assert body["status"] == "queued"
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


def stored_complaint(complaint_id: str = "8123456") -> dict:
    """A complaints-table row as the database returns it, including the evaluation labels."""

    return {
        "complaint_id": complaint_id,
        "narrative": NARRATIVE,
        "date_received": date(2026, 7, 1),
        "company": "EXAMPLE BANK",
        "state": "DE",
        "tags": [],
        "source": "replay",
        "true_product": "Credit card",
        "true_issue": "Fees or interest",
        "received_at": datetime(2026, 11, 16, 2, 0, tzinfo=timezone.utc),
    }


def make_enrichment(complaint_id: str = "8123456") -> EnrichmentRecord:
    return EnrichmentRecord(
        complaint_id=complaint_id,
        narrative_hash="abc",
        urgency="medium",
        urgency_reason="A fee was charged, but no money is at immediate risk.",
        summary="The customer was charged a late fee despite paying on time.",
        llm_model="gpt-6-luna",
        input_tokens=400,
        output_tokens=60,
        cost_usd=0.00007,
    )


def test_get_unknown_complaint_returns_404(make_app):
    response = make_app().client.get("/complaints/does-not-exist")

    assert response.status_code == 404


def test_get_complaint_without_a_result_is_queued(make_app):
    app = make_app()
    app.complaints["8123456"] = stored_complaint()

    response = app.client.get("/complaints/8123456")

    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["result"]) == ("queued", None)
    assert body["narrative"] == NARRATIVE


def test_get_complaint_with_a_result_shows_it(make_app):
    app = make_app()
    app.complaints["8123456"] = stored_complaint()
    app.results["8123456"] = ResultRecord(
        complaint_id="8123456",
        product="Credit card",
        issue="Fees or interest",
        confidence=0.88,
        model_version="classifier-v1",
        decided_by="model",
        status="done",
        created_at=datetime(2026, 11, 16, 2, 0, 1, tzinfo=timezone.utc),
    )

    body = app.client.get("/complaints/8123456").json()

    assert body["status"] == "done"
    result = body["result"]
    assert (result["product"], result["issue"], result["decided_by"]) == (
        "Credit card",
        "Fees or interest",
        "model",
    )
    assert result["confidence"] == 0.88
    assert result["decided_at"].startswith("2026-11-16T02:00:01")
    assert body["enrichment"] is None


def test_get_complaint_with_an_enrichment_shows_its_summary_and_urgency(make_app):
    app = make_app()
    app.complaints["8123456"] = stored_complaint()
    app.enrichments["8123456"] = make_enrichment()

    body = app.client.get("/complaints/8123456").json()

    assert body["enrichment"] == {
        "urgency": "medium",
        "urgency_reason": "A fee was charged, but no money is at immediate risk.",
        "summary": "The customer was charged a late fee despite paying on time.",
    }


def test_get_complaint_never_returns_internal_fields(make_app):
    app = make_app()
    app.complaints["8123456"] = stored_complaint()
    app.results["8123456"] = ResultRecord(
        complaint_id="8123456",
        product="Credit card",
        issue="Fees or interest",
        confidence=0.88,
        model_version="classifier-v1",
        decided_by="model",
        status="done",
    )
    app.enrichments["8123456"] = make_enrichment()

    body = app.client.get("/complaints/8123456").json()

    assert "true_product" not in body and "true_issue" not in body
    assert "model_version" not in body["result"]
    assert "cost_usd" not in body["enrichment"] and "input_tokens" not in body["enrichment"]


def make_result(status: str = "done") -> ResultRecord:
    return ResultRecord(
        complaint_id="8123456",
        product="Credit card",
        issue="Fees or interest",
        confidence=0.21 if status == "needs_review" else 0.88,
        model_version="classifier-v1",
        decided_by="model",
        status=status,
        review_reason="low_confidence" if status == "needs_review" else None,
    )


def test_recent_complaints_show_each_in_its_current_state(make_app):
    app = make_app()
    app.recent = [
        ComplaintView(stored_complaint("2"), make_result("needs_review"), make_enrichment("2")),
        ComplaintView(stored_complaint("1"), None, None),
    ]

    body = app.client.get("/complaints/recent").json()

    unsure, queued = body
    assert (unsure["complaint_id"], unsure["status"]) == ("2", "needs_review")
    assert (unsure["result"]["confidence"], unsure["result"]["review_reason"]) == (0.21, "low_confidence")
    assert unsure["enrichment"]["urgency"] == "medium"
    assert (queued["status"], queued["result"], queued["enrichment"]) == ("queued", None, None)
    assert queued["narrative_preview"] == NARRATIVE


def test_long_narratives_are_cut_to_a_preview(make_app):
    app = make_app()
    complaint = stored_complaint() | {"narrative": "x" * 1000}
    app.recent = [ComplaintView(complaint, None, None)]

    [item] = app.client.get("/complaints/recent").json()

    assert len(item["narrative_preview"]) == main.NARRATIVE_PREVIEW_CHARS


def test_recent_is_not_mistaken_for_a_complaint_id(make_app):
    response = make_app().client.get("/complaints/recent")

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("limit", [0, 201])
def test_recent_limit_must_be_between_1_and_200(make_app, limit):
    response = make_app().client.get(f"/complaints/recent?limit={limit}")

    assert response.status_code == 422


def test_stats_include_the_daily_llm_cap(make_app, monkeypatch):
    app = make_app()
    app.stats = {
        "complaints": 1000,
        "classified": 998,
        "needs_review": 74,
        "reviewed": 3,
        "enriched": 808,
        "llm_calls_today": 500,
        "llm_cost_today_usd": 0.036,
        "llm_cost_total_usd": 0.058,
        "median_classification_ms": 231.0,
        "median_enrichment_ms": None,
    }
    monkeypatch.setattr(main, "get_settings", lambda: Settings(_env_file=None, llm_daily_cap=500))

    body = app.client.get("/stats").json()

    assert (body["classified"], body["needs_review"], body["reviewed"]) == (998, 74, 3)
    assert (body["llm_calls_today"], body["llm_daily_cap"]) == (500, 500)
    assert body["median_enrichment_ms"] is None


def test_timeline_of_a_new_complaint_has_only_its_arrival(make_app):
    app = make_app()
    app.complaints["8123456"] = stored_complaint()

    timeline = app.client.get("/complaints/8123456").json()["timeline"]

    assert timeline["received_at"].startswith("2026-11-16T02:00:00")
    assert (timeline["classified_at"], timeline["summarised_at"], timeline["reviewed_at"]) == (None, None, None)


def test_timeline_shows_when_each_step_happened(make_app):
    app = make_app()
    app.complaints["8123456"] = stored_complaint()
    app.results["8123456"] = make_result().model_copy(
        update={
            "decided_by": "human",
            "created_at": datetime(2026, 11, 16, 2, 0, 0, 220000, tzinfo=timezone.utc),
            "updated_at": datetime(2026, 11, 16, 5, 12, tzinfo=timezone.utc),
        }
    )
    app.enrichments["8123456"] = make_enrichment().model_copy(
        update={"created_at": datetime(2026, 11, 16, 2, 0, 2, tzinfo=timezone.utc)}
    )

    timeline = app.client.get("/complaints/8123456").json()["timeline"]

    assert timeline["classified_at"].startswith("2026-11-16T02:00:00.22")
    assert timeline["summarised_at"].startswith("2026-11-16T02:00:02")
    assert timeline["reviewed_at"].startswith("2026-11-16T05:12")


def test_a_result_decided_by_the_model_has_no_review_time(make_app):
    app = make_app()
    app.complaints["8123456"] = stored_complaint()
    app.results["8123456"] = make_result().model_copy(
        update={"updated_at": datetime(2026, 11, 16, 2, 0, 1, tzinfo=timezone.utc)}
    )

    assert app.client.get("/complaints/8123456").json()["timeline"]["reviewed_at"] is None


def preflight(client: TestClient, origin: str):
    """The OPTIONS request a browser sends before a cross-origin POST with a JSON body."""

    return client.options(
        "/complaints",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )


def test_the_demo_site_may_call_the_api(make_app):
    allowed = main.get_settings().cors_origins[0]

    response = preflight(make_app().client, allowed)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == allowed


def test_other_sites_may_not_call_the_api(make_app):
    response = preflight(make_app().client, "https://somewhere-else.example")

    assert "access-control-allow-origin" not in response.headers


def test_eval_summary_lists_every_approach_and_the_threshold_sweep(make_app):
    body = make_app().client.get("/evals/summary").json()

    in_use = [entry for entry in body["approaches"] if entry["in_use"]]
    assert [entry["approach"] for entry in in_use] == ["classifier"]
    assert in_use[0]["sample_size"] == 1000
    assert body["confidence_threshold"]["rows"][0]["threshold"] == 0.0
