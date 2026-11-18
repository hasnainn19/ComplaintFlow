"""Unit tests for evals/run.py, with a fake classifier and a small sample."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from evals import run
from evals.config import EvalConfig
from pipeline.schemas import BaselineGuess

SAMPLE = pd.DataFrame(
    {
        "complaint_id": [3, 1, 2],
        "narrative": ["late fee charged", "card fee charged twice", "mortgage payment lost"],
        "product": ["Credit card", "Credit card", "Mortgage"],
        "issue": ["Fees or interest", "Fees or interest", "Trouble during payment process"],
    }
)

CONFIG = EvalConfig(name="baseline", approach="baseline", sample_file="unused.parquet")


class FakeClassifier:
    """Says Credit card / Fees or interest for every complaint."""

    def predict(self, narrative: str) -> BaselineGuess:
        return BaselineGuess(
            product="Credit card",
            product_confidence=0.9,
            issue="Fees or interest",
            issue_confidence=0.6,
            model_version="baseline-v1",
        )


def test_baseline_rows_have_the_answer_true_labels_and_timing():
    rows = run.run_baseline(SAMPLE, FakeClassifier())

    first = rows[0]
    assert first["complaint_id"] == "3"
    assert (first["true_product"], first["product"]) == ("Credit card", "Credit card")
    assert (first["product_confidence"], first["issue_confidence"]) == (0.9, 0.6)
    assert (first["status"], first["cost_usd"]) == ("done", 0.0)
    assert first["latency_ms"] >= 0


def test_score_compares_answers_with_the_true_labels():
    scores = run.score(run.run_baseline(SAMPLE, FakeClassifier()))

    # Right on the two credit card complaints, wrong on the mortgage one
    assert scores["product_accuracy"] == pytest.approx(2 / 3)
    assert scores["issue_accuracy"] == pytest.approx(2 / 3)
    assert scores["review_rate"] == 0.0
    assert scores["cost_per_1000_usd"] == 0.0
    assert scores["product_confusion"]["labels"] == ["Credit card", "Mortgage"]


def test_result_has_the_header_metrics_and_rows_sorted_by_complaint_id(monkeypatch):
    monkeypatch.setattr(run, "git_commit", lambda: {"commit": "abc123", "uncommitted_changes": False})

    result = run.build_result(CONFIG, run.run_baseline(SAMPLE, FakeClassifier()))

    assert (result["name"], result["approach"], result["sample_size"]) == ("baseline", "baseline", 3)
    assert result["git"]["commit"] == "abc123"
    assert result["config"]["sample_file"] == "unused.parquet"
    assert [row["complaint_id"] for row in result["rows"]] == ["1", "2", "3"]


def test_saved_result_is_named_by_config_and_time_and_reads_back(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "git_commit", lambda: {"commit": "abc123", "uncommitted_changes": False})
    result = run.build_result(CONFIG, run.run_baseline(SAMPLE, FakeClassifier()))

    path = run.save_result(result, tmp_path)

    assert path.name.startswith("baseline-") and path.name.endswith("Z.json")
    assert json.loads(path.read_text()) == result


def test_limit_takes_the_first_complaints(tmp_path):
    sample_file = tmp_path / "sample.parquet"
    SAMPLE.to_parquet(sample_file)
    config = EvalConfig(name="baseline", approach="baseline", sample_file=sample_file, limit=2)

    assert len(run.load_sample(config)) == 2
