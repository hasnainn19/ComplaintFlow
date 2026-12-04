"""Unit tests for evals/run_evaluation.py, with a stub classifier and a small sample."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pandas as pd
import pytest

from evals import run_evaluation
from evals.config import EvalConfig

SAMPLE = pd.DataFrame(
    {
        "complaint_id": [3, 1, 2],
        "narrative": ["late fee charged", "card fee charged twice", "mortgage payment lost"],
        "product": ["Credit card", "Credit card", "Mortgage"],
        "issue": ["Fees or interest", "Fees or interest", "Trouble during payment process"],
    }
)

CONFIG = EvalConfig(name="classifier", approach="classifier", split="test", sample_file="unused.parquet")


class StubClassifier:
    """Answers Credit card / Fees or interest at 0.8 confidence for every complaint."""

    def predict(self, narrative):
        return SimpleNamespace(product="Credit card", issue="Fees or interest", confidence=0.8)


def test_classifier_rows_have_the_answer_its_confidence_and_timing():
    rows = run_evaluation.run_classifier(SAMPLE, StubClassifier())

    first = rows[0]
    assert first["complaint_id"] == "3"
    assert (first["true_product"], first["product"]) == ("Credit card", "Credit card")
    assert (first["issue"], first["confidence"]) == ("Fees or interest", 0.8)
    assert (first["status"], first["cost_usd"]) == ("done", 0.0)
    assert first["latency_ms"] >= 0


def test_score_compares_answers_with_the_true_labels():
    scores = run_evaluation.score(run_evaluation.run_classifier(SAMPLE, StubClassifier()))

    # Right on the two credit card complaints, wrong on the mortgage one
    assert scores["product_accuracy"] == pytest.approx(2 / 3)
    assert scores["issue_accuracy"] == pytest.approx(2 / 3)
    assert scores["review_rate"] == 0.0
    assert scores["cost_per_1000_usd"] == 0.0
    assert scores["product_confusion"]["labels"] == ["Credit card", "Mortgage"]


def test_result_has_the_header_metrics_and_rows_sorted_by_complaint_id(monkeypatch):
    monkeypatch.setattr(run_evaluation, "git_commit", lambda: {"commit": "abc123", "uncommitted_changes": False})

    rows = run_evaluation.run_classifier(SAMPLE, StubClassifier())
    result = run_evaluation.build_result(CONFIG, rows)

    assert (result["name"], result["approach"], result["sample_size"]) == ("classifier", "classifier", 3)
    assert result["git"]["commit"] == "abc123"
    assert result["config"]["sample_file"] == "unused.parquet"
    assert [row["complaint_id"] for row in result["rows"]] == ["1", "2", "3"]


def test_saved_result_is_named_by_config_and_time_and_reads_back(monkeypatch, tmp_path):
    monkeypatch.setattr(run_evaluation, "git_commit", lambda: {"commit": "abc123", "uncommitted_changes": False})
    rows = run_evaluation.run_classifier(SAMPLE, StubClassifier())
    result = run_evaluation.build_result(CONFIG, rows)

    path = run_evaluation.save_result(result, tmp_path)

    assert path.name.startswith("classifier-") and path.name.endswith("Z.json")
    assert json.loads(path.read_text()) == result


def test_limit_takes_the_first_complaints(tmp_path):
    sample_file = tmp_path / "sample.parquet"
    SAMPLE.to_parquet(sample_file)
    config = EvalConfig(
        name="classifier", approach="classifier", split="test", sample_file=sample_file, limit=2
    )

    assert len(run_evaluation.load_sample(config)) == 2


def test_latest_classifier_result_is_the_newest_file(tmp_path):
    names = [
        "classifier-2026-11-20T00-00-00Z.json",
        "classifier-2026-11-21T00-00-00Z.json",
        "llm-2026-11-22T00-00-00Z.json",
    ]
    for name in names:
        (tmp_path / name).write_text("{}")

    latest = run_evaluation.latest_classifier_result(tmp_path)

    assert latest.name == "classifier-2026-11-21T00-00-00Z.json"
