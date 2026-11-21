"""Unit tests for evals/review_threshold.py, on hand-made classifier rows."""

from __future__ import annotations

import pytest

from evals import review_threshold as rt


def row(complaint_id: str, confidence: float, correct: bool) -> dict:
    return {
        "complaint_id": complaint_id,
        "true_product": "Credit card",
        "true_issue": "Fees or interest",
        "product": "Credit card" if correct else "Mortgage",
        "issue": "Fees or interest" if correct else "Payoff",
        "confidence": confidence,
    }


# The two unsure answers are both wrong, the two sure ones both right
ROWS = [row("1", 0.10, False), row("2", 0.25, False), row("3", 0.60, True), row("4", 0.90, True)]


def test_answers_below_the_threshold_count_as_reviewed():
    scores = rt.scores_at(ROWS, 0.30)

    assert scores["review_rate"] == 0.5
    assert scores["kept_issue_accuracy"] == 1.0
    assert scores["reviewed_issue_accuracy"] == 0.0


def test_an_answer_at_the_threshold_is_kept():
    assert rt.scores_at(ROWS, 0.25)["review_rate"] == 0.25


def test_with_nothing_reviewed_the_reviewed_accuracy_is_missing():
    scores = rt.scores_at(ROWS, 0.0)

    assert scores["review_rate"] == 0.0
    assert scores["kept_product_accuracy"] == pytest.approx(0.5)
    assert scores["reviewed_issue_accuracy"] is None


def test_with_everything_reviewed_the_kept_scores_are_missing():
    scores = rt.scores_at(ROWS, 0.95)

    assert scores["review_rate"] == 1.0
    assert scores["kept_issue_accuracy"] is None and scores["kept_issue_macro_f1"] is None


def test_sweep_goes_from_the_lowest_threshold_up():
    table = rt.sweep(ROWS, [0.5, 0.2])

    assert [entry["threshold"] for entry in table] == [0.2, 0.5]
    assert "0.20" in rt.format_table(table)


def test_latest_classifier_result_is_the_newest_file(tmp_path):
    names = [
        "classifier-2026-11-20T00-00-00Z.json",
        "classifier-2026-11-21T00-00-00Z.json",
        "llm-2026-11-22T00-00-00Z.json",
    ]
    for name in names:
        (tmp_path / name).write_text("{}")

    assert rt.latest_classifier_result(tmp_path).name == "classifier-2026-11-21T00-00-00Z.json"


def test_chart_is_saved(tmp_path):
    pytest.importorskip("matplotlib")

    rt.plot_chart(rt.sweep(ROWS, rt.THRESHOLDS), tmp_path)

    assert (tmp_path / rt.CHART_FILE).stat().st_size > 0


class RecordingAxes:
    """Records each label and whether it went above the line, in place of a matplotlib axes."""

    def __init__(self):
        self.labels = []

    def annotate(self, text, xy, xytext, **style):
        self.labels.append((text, xytext[1] > 0))


def test_labels_start_at_0_30():
    table = [
        {"threshold": threshold, "review_rate": threshold / 2, "kept_issue_accuracy": 0.6}
        for threshold in (0.0, 0.1, 0.2, 0.3, 0.4)
    ]
    axes = RecordingAxes()

    rt.label_thresholds(axes, table, field="kept_issue_accuracy", above=False)

    assert axes.labels == [("0.30", False), ("0.40", False)]


def test_product_labels_go_above_the_line():
    table = [
        {"threshold": 0.3, "review_rate": 0.07, "kept_product_accuracy": 0.866},
        {"threshold": 0.5, "review_rate": 0.29, "kept_product_accuracy": 0.910},
    ]
    axes = RecordingAxes()

    rt.label_thresholds(axes, table, field="kept_product_accuracy", above=True)

    assert axes.labels == [("0.30", True), ("0.50", True)]
