"""Unit tests for evals/metrics.py, on small inputs whose answers can be worked out by hand."""

from __future__ import annotations

import json

import pytest

from evals.metrics import (
    accuracy,
    confusion,
    cost_per_1000,
    latency_percentiles,
    macro_f1,
    review_rate,
    review_reason_rates,
)


def test_accuracy_is_the_share_of_matches():
    assert accuracy(["a", "a", "b", "b"], ["a", "b", "b", "b"]) == 0.75


def test_macro_f1_is_perfect_when_everything_matches():
    assert macro_f1(["a", "b", "c"], ["a", "b", "c"]) == 1.0


def test_macro_f1_weighs_a_rare_label_as_much_as_a_common_one():
    # Common label "a" always right, rare label "b" always wrong:
    # accuracy is high, but macro-F1 averages F1(a) = 0.947 and F1(b) = 0
    true = ["a"] * 9 + ["b"]
    predicted = ["a"] * 10

    assert accuracy(true, predicted) == 0.9
    assert macro_f1(true, predicted) == pytest.approx((18 / 19) / 2)


def test_macro_f1_does_not_count_a_label_that_only_appears_in_predictions():
    # "c" is never a true label, so the average is over "a" and "b" only
    assert macro_f1(["a", "b"], ["a", "c"]) == pytest.approx(0.5)


def test_confusion_counts_true_against_predicted_and_saves_to_json():
    result = confusion(["a", "a", "b"], ["a", "b", "b"])

    assert result == {"labels": ["a", "b"], "matrix": [[1, 1], [0, 1]]}
    assert json.loads(json.dumps(result)) == result


def test_cost_per_1000_scales_the_average():
    assert cost_per_1000([0.0002, 0.0004]) == pytest.approx(0.3)


def test_latency_percentiles():
    result = latency_percentiles(list(range(1, 101)))

    assert result["median_ms"] == pytest.approx(50.5)
    assert result["p95_ms"] == pytest.approx(95.05)


def test_review_rate_is_the_share_needing_review():
    assert review_rate(["done", "needs_review", "done", "done"]) == 0.25


def test_review_reason_rates_are_shares_of_all_complaints():
    reasons = [None, "low_llm_confidence", None, "invalid_output", "low_llm_confidence"]

    assert review_reason_rates(reasons) == {"invalid_output": 0.2, "low_llm_confidence": 0.4}


@pytest.mark.parametrize(
    ("function", "empty_result"),
    [
        (lambda: accuracy([], []), 0.0),
        (lambda: macro_f1([], []), 0.0),
        (lambda: cost_per_1000([]), 0.0),
        (lambda: review_rate([]), 0.0),
        (lambda: latency_percentiles([]), {"median_ms": None, "p95_ms": None}),
        (lambda: confusion([], []), {"labels": [], "matrix": []}),
        (lambda: review_reason_rates([]), {}),
    ],
)
def test_empty_input_gives_an_empty_result_instead_of_an_error(function, empty_result):
    assert function() == empty_result
