"""Unit tests for evals/hybrid_threshold_sweep.py, on hand-made baseline and LLM rows."""

from __future__ import annotations

from evals import hybrid_threshold_sweep as ts

ALLOWED_ISSUES = {"Credit card": ["Fees or interest"]}


def baseline_row(complaint_id: str, confidence: float) -> dict:
    return {
        "complaint_id": complaint_id,
        "true_product": "Credit card",
        "true_issue": "Fees or interest",
        "product": "Credit card",
        "issue": "Fees or interest",
        "product_confidence": confidence,
        "issue_confidence": confidence,
        "latency_ms": 10.0,
    }


def llm_row(complaint_id: str, confidence: float) -> dict:
    return {
        "complaint_id": complaint_id,
        "product": "Credit card",
        "issue": "Fees or interest",
        "llm_confidence": confidence,
        "urgency": "medium",
        "urgency_reason": "A fee was charged.",
        "summary": "The customer was charged a fee.",
        "cost_usd": 0.0004,
        "latency_ms": 2000.0,
    }


# Baseline confidences spread from 0.35 to 0.75, LLM confidences from 0.55 to 0.99
BASELINE_ROWS = [baseline_row(str(i), 0.35 + 0.1 * i) for i in range(5)]
LLM_ROWS = [llm_row(str(i), [0.55, 0.75, 0.9, 0.96, 0.99][i]) for i in range(5)]


def entry(entries: list[dict], baseline: float, llm: float) -> dict:
    return next(e for e in entries if e["baseline_threshold"] == baseline and e["llm_threshold"] == llm)


def test_every_pair_of_thresholds_is_summarized():
    entries = ts.sweep(BASELINE_ROWS, LLM_ROWS, ALLOWED_ISSUES)

    assert len(entries) == len(ts.BASELINE_THRESHOLDS) * len(ts.LLM_THRESHOLDS)


def test_lower_baseline_threshold_keeps_more_baseline_answers_and_costs_less():
    entries = ts.sweep(BASELINE_ROWS, LLM_ROWS, ALLOWED_ISSUES)

    low, high = entry(entries, 0.40, 0.50), entry(entries, 0.80, 0.50)

    # At 0.40 the baseline keeps the four complaints at 0.45 and above; at 0.80 none
    assert (low["baseline_share"], high["baseline_share"]) == (0.8, 0.0)
    assert low["cost_per_1000_usd"] < high["cost_per_1000_usd"]


def test_higher_llm_threshold_sends_more_to_review():
    entries = ts.sweep(BASELINE_ROWS, LLM_ROWS, ALLOWED_ISSUES)

    review_rates = [entry(entries, 0.80, llm)["review_rate"] for llm in ts.LLM_THRESHOLDS]

    assert review_rates == sorted(review_rates)
    assert entry(entries, 0.80, 0.50)["review_rate"] == 0.0
    assert entry(entries, 0.80, 0.97)["review_rate"] == 0.8


def test_accuracy_not_sent_to_review_has_no_value_when_everything_goes_to_review():
    rows = [
        {"status": "needs_review", "source": "llm", "true_product": "A", "product": "A",
         "true_issue": "x", "issue": "x", "cost_usd": 0.0}
    ]

    summary = ts.summarize(rows, 0.80, 0.99)

    assert summary["not_sent_to_review_issue_accuracy"] is None
    assert summary["review_rate"] == 1.0


def test_every_chart_is_written(tmp_path):
    references = {
        "Baseline only": {"product_accuracy": 0.83, "issue_accuracy": 0.54},
        "LLM only": {"product_accuracy": 0.82, "issue_accuracy": 0.51},
    }

    ts.plot_charts(ts.sweep(BASELINE_ROWS, LLM_ROWS, ALLOWED_ISSUES), references, tmp_path)

    for name in ts.CHART_FILES:
        assert (tmp_path / name).stat().st_size > 0
