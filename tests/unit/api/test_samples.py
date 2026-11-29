"""Unit tests for the example complaints visitors can start from."""

from __future__ import annotations

from api.routes.complaints import ComplaintIn
from pipeline import samples
from scripts.make_samples import SAMPLE_COUNT


def sample(product: str, issue: str) -> dict:
    return {
        "narrative": f"A complaint about {product.lower()}, long enough to be a valid narrative.",
        "company": None,
        "state": None,
        "product": product,
        "issue": issue,
    }


CARD_FEES = sample("Credit card", "Fees or interest")
CARD_CLOSING = sample("Credit card", "Closing your account")
MORTGAGE = sample("Mortgage", "Payoff")


def test_examples_cover_each_product_before_repeating_one(monkeypatch):
    monkeypatch.setattr(samples, "load_samples", lambda: [CARD_FEES, CARD_CLOSING, MORTGAGE])

    assert samples.example_samples(count=2) == [CARD_FEES, MORTGAGE]


def test_examples_fill_up_from_repeated_products_ordered_by_product(monkeypatch):
    monkeypatch.setattr(samples, "load_samples", lambda: [MORTGAGE, CARD_FEES, CARD_CLOSING])

    assert samples.example_samples(count=3) == [CARD_CLOSING, CARD_FEES, MORTGAGE]


def test_the_api_lists_the_examples(make_app, monkeypatch):
    monkeypatch.setattr(samples, "load_samples", lambda: [CARD_FEES, MORTGAGE])
    app = make_app()

    response = app.client.get("/complaints/samples")

    assert response.status_code == 200
    assert [(item["product"], item["issue"]) for item in response.json()] == [
        ("Credit card", "Fees or interest"),
        ("Mortgage", "Payoff"),
    ]


def test_every_sample_is_a_valid_complaint_with_its_labels():
    every_sample = samples.load_samples()

    assert len(every_sample) == SAMPLE_COUNT
    for sample in every_sample:
        ComplaintIn(narrative=sample["narrative"], company=sample["company"], state=sample["state"])
        assert sample["product"] and sample["issue"]
