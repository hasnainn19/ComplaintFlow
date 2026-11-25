"""Unit tests for the review queue, the choices a reviewer has and recording a decision."""

from __future__ import annotations

import pytest

from api import auth
from api.routes import review
from pipeline.db import ComplaintView
from pipeline.schemas import ClassifiedEvent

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

    first, second = app.client.get("/review/queue").json()["items"]

    assert first["narrative"] == long_narrative
    assert (first["result"]["product"], first["result"]["confidence"]) == ("Credit card", 0.21)
    assert first["result"]["review_reason"] == "low_confidence"
    assert first["enrichment"]["urgency"] == "medium"
    assert (second["complaint_id"], second["enrichment"]) == ("2", None)


def test_queue_never_returns_internal_fields(make_app):
    app = make_app()
    app.queue = [ComplaintView(stored_complaint(), make_result("needs_review"), make_enrichment())]

    [item] = app.client.get("/review/queue").json()["items"]

    assert "true_product" not in item and "true_issue" not in item
    assert "model_version" not in item["result"]
    assert "cost_usd" not in item["enrichment"]


def test_queue_needs_no_sign_in(make_app):
    response = make_app().client.get("/review/queue")

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0}


def test_queue_comes_a_page_at_a_time_with_the_total(make_app):
    app = make_app()
    app.queue = [ComplaintView(stored_complaint(str(i)), make_result("needs_review"), None) for i in range(5)]

    body = app.client.get("/review/queue?limit=2&offset=2").json()

    assert [item["complaint_id"] for item in body["items"]] == ["2", "3"]
    assert body["total"] == 5


def test_labels_list_each_product_with_its_issues(make_app):
    body = make_app().client.get("/review/labels").json()

    assert body == [
        {"product": "Credit card", "issues": ["Fees or interest", "Closing your account"]},
        {"product": "Mortgage", "issues": ["Payoff"]},
    ]


def test_labels_are_unavailable_without_the_classifier_files(make_app, monkeypatch):
    def missing():
        raise FileNotFoundError("models/classifier/v1/metadata.json")

    app = make_app()
    monkeypatch.setattr(review, "allowed_pairs", missing)

    assert app.client.get("/review/labels").status_code == 503


def signed_in() -> dict:
    token, _ = auth.create_token()

    return {"Authorization": f"Bearer {token}"}


def waiting_app(make_app, **options):
    """An app with complaint 8123456 waiting for review, the classifier having said Credit card / Fees or interest."""

    app = make_app(**options)
    app.results["8123456"] = make_result("needs_review")

    return app


def decide(app, product: str, issue: str, headers: dict | None = None):
    return app.client.post("/review/8123456", json={"product": product, "issue": issue}, headers=headers)


def test_confirming_keeps_the_answer_and_marks_it_decided_by_a_person(make_app):
    app = waiting_app(make_app)

    response = decide(app, "Credit card", "Fees or interest", signed_in())

    assert response.status_code == 200
    body = response.json()
    assert body["action"] == "confirmed"
    assert (body["result"]["product"], body["result"]["issue"]) == ("Credit card", "Fees or interest")
    assert body["result"]["decided_by"] == "human"
    assert app.reviews == [("8123456", review.REVIEWER, "confirmed")]


def test_correcting_saves_the_reviewers_answer_and_publishes_it(make_app):
    app = waiting_app(make_app)

    body = decide(app, "Credit card", "Closing your account", signed_in()).json()

    assert (body["action"], body["result"]["issue"]) == ("corrected", "Closing your account")

    [(topic, key, value)] = app.producer.sent
    assert (topic, key) == ("complaints.classified", b"8123456")
    event = ClassifiedEvent.model_validate_json(value)
    assert (event.event, event.result.issue, event.result.status) == ("reviewed", "Closing your account", "done")


def test_deciding_needs_a_reviewer_token(make_app):
    app = waiting_app(make_app)

    response = decide(app, "Credit card", "Fees or interest")

    assert response.status_code == 401
    assert app.results["8123456"].status == "needs_review"


@pytest.mark.parametrize(("product", "issue"), [("Credit card", "Payoff"), ("Pet insurance", "Fees or interest")])
def test_only_pairs_the_classifier_uses_can_be_chosen(make_app, product, issue):
    app = waiting_app(make_app)

    assert decide(app, product, issue, signed_in()).status_code == 422
    assert app.reviews == []


def test_a_complaint_already_decided_cannot_be_reviewed_again(make_app):
    app = waiting_app(make_app)
    decide(app, "Credit card", "Fees or interest", signed_in())

    response = decide(app, "Mortgage", "Payoff", signed_in())

    assert response.status_code == 409
    assert app.results["8123456"].product == "Credit card"


def test_reviewing_an_unknown_complaint_returns_404(make_app):
    body = {"product": "Mortgage", "issue": "Payoff"}

    response = make_app().client.post("/review/nope", json=body, headers=signed_in())

    assert response.status_code == 404


def test_the_decision_stands_when_kafka_is_down(make_app):
    app = waiting_app(make_app, kafka_up=False)

    response = decide(app, "Mortgage", "Payoff", signed_in())

    assert response.status_code == 200
    assert app.results["8123456"].product == "Mortgage"
