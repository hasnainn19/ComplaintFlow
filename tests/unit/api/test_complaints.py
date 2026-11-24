"""Unit tests for submitting complaints and reading them back."""

from __future__ import annotations

from datetime import date, datetime, timezone

import psycopg
import pytest

from api import dependencies, main
from api.routes import complaints
from pipeline.db import ComplaintView
from pipeline.schemas import ComplaintMessage, EnrichmentRecord, ResultRecord

NARRATIVE = "I was charged a late fee even though I paid on time."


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


def test_blank_company_and_state_are_saved_as_none(make_app):
    app = make_app()

    response = app.client.post("/complaints", json={"narrative": NARRATIVE, "company": "  ", "state": ""})

    assert response.status_code == 202
    [saved] = app.saved
    assert (saved.company, saved.state) == (None, None)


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
    del main.app.dependency_overrides[dependencies.get_conn]

    def refuse(settings):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(dependencies, "connect", refuse)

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

    assert len(item["narrative_preview"]) == complaints.NARRATIVE_PREVIEW_CHARS


def test_recent_is_not_mistaken_for_a_complaint_id(make_app):
    response = make_app().client.get("/complaints/recent")

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.parametrize("limit", [0, 201])
def test_recent_limit_must_be_between_1_and_200(make_app, limit):
    response = make_app().client.get(f"/complaints/recent?limit={limit}")

    assert response.status_code == 422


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



SAMPLE = {
    "narrative": NARRATIVE,
    "company": "EXAMPLE BANK",
    "state": "DE",
    "product": "Credit card",
    "issue": "Fees or interest",
}


def test_a_sample_is_queued_with_its_true_labels(make_app, monkeypatch):
    app = make_app()
    monkeypatch.setattr(complaints, "load_samples", lambda: [SAMPLE])

    response = app.client.post("/complaints/samples")

    assert response.status_code == 202
    complaint_id = response.json()["complaint_id"]
    assert complaint_id.startswith("sample-")

    [saved] = app.saved
    assert (saved.source, saved.narrative, saved.company, saved.state) == ("sample", NARRATIVE, "EXAMPLE BANK", "DE")
    assert app.labels[complaint_id] == ("Credit card", "Fees or interest")

    [(topic, key, _)] = app.producer.sent
    assert (topic, key) == ("complaints.raw", complaint_id.encode())


def test_samples_share_the_hourly_limit_with_submissions(make_app, monkeypatch):
    app = make_app(try_it_limit=1)
    monkeypatch.setattr(complaints, "load_samples", lambda: [SAMPLE])

    app.client.post("/complaints", json={"narrative": NARRATIVE})

    assert app.client.post("/complaints/samples").status_code == 429


def test_every_sample_is_a_valid_complaint_with_its_labels():
    samples = complaints.load_samples()

    assert len(samples) == 200
    for sample in samples:
        complaints.ComplaintIn(narrative=sample["narrative"], company=sample["company"], state=sample["state"])
        assert sample["product"] and sample["issue"]
