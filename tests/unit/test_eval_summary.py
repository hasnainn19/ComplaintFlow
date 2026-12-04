"""Unit tests for api/eval_summary.py, on hand-made result files and on the committed ones."""

from __future__ import annotations

import json
from pathlib import Path

from api.eval_summary import load_summary


def save_run(results_dir: Path, name: str, stamp: str, product_accuracy: float) -> None:
    metrics = {
        "product_accuracy": product_accuracy,
        "issue_accuracy": 0.5,
        "issue_macro_f1": 0.4,
        "cost_per_1000_usd": 0.0,
        "median_ms": 10.0,
        "p95_ms": 20.0,
        "product_confusion": {"labels": ["Credit card", "Mortgage"], "matrix": [[9, 1], [2, 8]]},
    }
    run = {"created_at": "2026-11-21T04:43:50+00:00", "sample_size": 1000, "metrics": metrics, "rows": []}

    folder = results_dir / "classifications" / "test"
    folder.mkdir(parents=True, exist_ok=True)

    (folder / f"{name}-{stamp}.json").write_text(json.dumps(run))


def save_sweep(results_dir: Path, stamp: str) -> None:
    folder = results_dir / "threshold_tuning" / f"confidence-threshold-{stamp}"
    folder.mkdir(parents=True)
    row = {
        "threshold": 0.3,
        "review_rate": 0.074,
        "kept_product_accuracy": 0.866,
        "kept_issue_accuracy": 0.609,
        "kept_issue_macro_f1": 0.496,
        "reviewed_issue_accuracy": 0.297,
    }

    (folder / "results.json").write_text(json.dumps({"current_threshold": 0.3, "results": [row]}))


def test_each_approach_uses_its_newest_run_in_the_order_they_were_tried(tmp_path):
    save_run(tmp_path, "classifier", "2026-11-21T04-43-50Z", 0.849)
    save_run(tmp_path, "baseline", "2026-11-18T00-00-00Z", 0.700)
    save_run(tmp_path, "baseline", "2026-11-19T08-26-41Z", 0.823)

    approaches = load_summary(tmp_path)["approaches"]

    assert [entry["approach"] for entry in approaches] == ["baseline", "classifier"]
    assert approaches[0]["product_accuracy"] == 0.823
    assert (approaches[0]["in_use"], approaches[1]["in_use"]) == (False, True)
    assert "product_confusion" not in approaches[0]


def test_the_product_confusion_matrix_is_the_classifiers(tmp_path):
    save_run(tmp_path, "baseline", "2026-11-19T08-26-41Z", 0.823)
    save_run(tmp_path, "classifier", "2026-11-21T04-43-50Z", 0.849)

    confusion = load_summary(tmp_path)["product_confusion"]

    assert confusion == {"labels": ["Credit card", "Mortgage"], "matrix": [[9, 1], [2, 8]]}


def test_without_a_classifier_run_there_is_no_confusion_matrix(tmp_path):
    save_run(tmp_path, "baseline", "2026-11-19T08-26-41Z", 0.823)

    assert load_summary(tmp_path)["product_confusion"] is None


def test_the_newest_confidence_threshold_sweep_is_included(tmp_path):
    save_sweep(tmp_path, "2026-11-22T07-34-08Z")

    sweep = load_summary(tmp_path)["confidence_threshold"]

    assert sweep["current_threshold"] == 0.3
    assert sweep["rows"][0]["review_rate"] == 0.074


def test_no_saved_runs_give_an_empty_summary(tmp_path):
    assert load_summary(tmp_path) == {"approaches": [], "product_confusion": None, "confidence_threshold": None}


def test_the_committed_results_load():
    summary = load_summary()

    assert [entry["approach"] for entry in summary["approaches"]] == ["baseline", "llm", "hybrid", "classifier"]
    assert summary["confidence_threshold"]["current_threshold"] == 0.3
    assert len(summary["product_confusion"]["labels"]) == 11
