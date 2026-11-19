"""Unit tests for evals/hybrid.py, on hand-made baseline and LLM rows."""

from __future__ import annotations

import pytest

from evals.hybrid import combine

ALLOWED_ISSUES = {"Credit card": ["Fees or interest"], "Mortgage": ["Trouble during payment process"]}
ISSUE_FOR = {"Credit card": "Fees or interest", "Mortgage": "Trouble during payment process"}


def baseline_row(complaint_id: str, product: str = "Credit card", confidence: float = 0.95) -> dict:
    return {
        "complaint_id": complaint_id,
        "true_product": "Credit card",
        "true_issue": "Fees or interest",
        "product": product,
        "issue": ISSUE_FOR[product],
        "product_confidence": confidence,
        "issue_confidence": confidence,
        "latency_ms": 10.0,
    }


def llm_row(complaint_id: str, product: str | None = "Credit card", confidence: float = 0.97) -> dict:
    return {
        "complaint_id": complaint_id,
        "product": product,
        "issue": ISSUE_FOR.get(product),
        "llm_confidence": confidence if product else None,
        "urgency": "medium" if product else None,
        "urgency_reason": "A fee was charged." if product else None,
        "summary": "The customer was charged a fee." if product else None,
        "cost_usd": 0.0004,
        "latency_ms": 2000.0,
    }


def combine_one(baseline: dict, llm: dict) -> dict:
    [row] = combine([baseline], [llm], ALLOWED_ISSUES, baseline_threshold=0.80, llm_confidence_threshold=0.60)

    return row


def test_confident_baseline_answer_is_kept_at_no_cost():
    row = combine_one(baseline_row("1", confidence=0.95), llm_row("1"))

    assert (row["source"], row["status"]) == ("baseline", "done")
    assert (row["cost_usd"], row["latency_ms"]) == (0.0, 10.0)
    assert row["llm_confidence"] is None


def test_unsure_baseline_uses_the_llm_and_adds_its_cost_and_time():
    row = combine_one(baseline_row("1", confidence=0.50), llm_row("1", confidence=0.97))

    assert (row["source"], row["status"], row["review_reason"]) == ("llm", "done", None)
    assert (row["cost_usd"], row["latency_ms"]) == (0.0004, 2010.0)
    assert row["llm_confidence"] == 0.97


def test_unsure_llm_answer_goes_to_review():
    row = combine_one(baseline_row("1", confidence=0.50), llm_row("1", confidence=0.40))

    assert (row["status"], row["review_reason"]) == ("needs_review", "low_llm_confidence")


def test_llm_disagreeing_with_a_fairly_sure_baseline_goes_to_review():
    row = combine_one(baseline_row("1", product="Mortgage", confidence=0.70), llm_row("1", product="Credit card"))

    assert (row["source"], row["review_reason"]) == ("llm", "disagreement")


def test_no_valid_llm_answer_falls_back_to_the_baseline_answer_in_review():
    row = combine_one(baseline_row("1", product="Mortgage", confidence=0.50), llm_row("1", product=None))

    assert (row["source"], row["product"]) == ("baseline_fallback", "Mortgage")
    assert (row["status"], row["review_reason"]) == ("needs_review", "invalid_output")
    assert row["cost_usd"] == 0.0004


def test_baseline_pair_never_seen_in_training_is_not_trusted():
    baseline = baseline_row("1", confidence=0.95) | {"issue": "Trouble during payment process"}

    assert combine_one(baseline, llm_row("1"))["source"] == "llm"


def test_runs_covering_different_complaints_are_refused():
    with pytest.raises(ValueError, match="do not cover the same complaints"):
        combine([baseline_row("1"), baseline_row("2")], [llm_row("1")], ALLOWED_ISSUES, 0.80, 0.60)


def test_rows_are_sorted_by_complaint_id():
    rows = combine(
        [baseline_row("2"), baseline_row("1")], [llm_row("1"), llm_row("2")], ALLOWED_ISSUES, 0.80, 0.60
    )

    assert [row["complaint_id"] for row in rows] == ["1", "2"]
