"""Unit tests for evals/ci_check.py, on hand-made rows."""

from __future__ import annotations

import pytest

from evals import ci_check


def row(complaint_id: str, product: str, issue: str) -> dict:
    return {
        "complaint_id": complaint_id,
        "true_product": "Credit card",
        "true_issue": "Fees or interest",
        "product": product,
        "issue": issue,
    }


RIGHT = ("Credit card", "Fees or interest")
WRONG = ("Mortgage", "Payoff")

SAVED = [row(str(i), *RIGHT) for i in range(100)]


def test_the_same_answers_pass():
    comparison = ci_check.compare([dict(r) for r in SAVED], SAVED)

    assert comparison["agreement"] == 1.0
    assert comparison["product_accuracy"] == comparison["saved_product_accuracy"] == 1.0
    assert ci_check.failures(comparison) == []


def test_lower_accuracy_and_different_answers_fail():
    rows = [row(str(i), *(WRONG if i < 10 else RIGHT)) for i in range(100)]

    problems = ci_check.failures(ci_check.compare(rows, SAVED))

    assert any("product accuracy fell from 1.000 to 0.900" in problem for problem in problems)
    assert any("issue accuracy" in problem for problem in problems)
    assert any("90.0% of answers match" in problem for problem in problems)


def test_one_different_answer_in_a_hundred_is_within_the_limits():
    rows = [row(str(i), *(WRONG if i == 0 else RIGHT)) for i in range(100)]

    assert ci_check.failures(ci_check.compare(rows, SAVED)) == []


def test_a_complaint_missing_from_the_saved_run_is_an_error():
    with pytest.raises(ValueError, match="not in the saved run"):
        ci_check.compare([row("unknown", *RIGHT)], SAVED)
