"""Unit tests for the review queue."""

from __future__ import annotations

from pipeline.db import ComplaintView

from factories import NARRATIVE, make_enrichment, make_result, stored_complaint


def test_queue_shows_each_complaint_in_full_with_the_classifiers_answer(make_app):
    app = make_app()
    long_narrative = NARRATIVE + " " + "x" * 1000
    app.queue = [
        ComplaintView(
            stored_complaint("1") | {"narrative": long_narrative}, make_result("needs_review"), make_enrichment("1")
        ),
        ComplaintView(stored_complaint("2"), make_result("needs_review"), None),
    ]

    first, second = app.client.get("/review/queue").json()

    assert first["narrative"] == long_narrative
    assert (first["result"]["product"], first["result"]["confidence"]) == ("Credit card", 0.21)
    assert first["result"]["review_reason"] == "low_confidence"
    assert first["enrichment"]["urgency"] == "medium"
    assert (second["complaint_id"], second["enrichment"]) == ("2", None)


def test_queue_never_returns_internal_fields(make_app):
    app = make_app()
    app.queue = [ComplaintView(stored_complaint(), make_result("needs_review"), make_enrichment())]

    [item] = app.client.get("/review/queue").json()

    assert "true_product" not in item and "true_issue" not in item
    assert "model_version" not in item["result"]
    assert "cost_usd" not in item["enrichment"]


def test_queue_needs_no_sign_in(make_app):
    response = make_app().client.get("/review/queue")

    assert response.status_code == 200
    assert response.json() == []


def test_queue_limit_is_respected(make_app):
    app = make_app()
    app.queue = [ComplaintView(stored_complaint(str(i)), make_result("needs_review"), None) for i in range(5)]

    assert len(app.client.get("/review/queue?limit=2").json()) == 2
