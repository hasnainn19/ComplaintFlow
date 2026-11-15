"""Unit tests for scripts/train_baseline.py, using a small synthetic dataset that is easy to learn."""

from __future__ import annotations

import json
from datetime import date, timedelta

import joblib
import numpy as np
import pandas as pd
import pytest

from scripts import train_baseline as tb

# Each (product, issue) pair has its own vocabulary so a tiny model can learn it.
PAIRS = {
    ("Credit card", "Fees"): "annual fee charged twice on my card statement",
    ("Credit card", "Billing dispute"): "merchant charge disputed refund never credited card",
    ("Mortgage", "Fees"): "escrow fee added to my mortgage payment",
    ("Mortgage", "Payoff"): "loan payoff quote wrong mortgage closing",
}

SMALL = tb.BaselineSettings(max_features=500, calibration_folds=2, n_jobs=1)


def make_frame(rows_per_pair: int, start: date) -> pd.DataFrame:
    rows = []
    for i in range(rows_per_pair):
        for (product, issue), text in PAIRS.items():
            rows.append(
                {
                    "complaint_id": f"{product[:2]}-{issue[:2]}-{i}-{start}",
                    "date_received": start + timedelta(days=i % 20),
                    "narrative": f"{text} complaint number {i}",
                    "product": product,
                    "issue": issue,
                }
            )

    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def trained() -> tb.TrainedBaseline:
    train_df = make_frame(30, date(2026, 1, 1))
    val_df = make_frame(10, date(2026, 3, 1))

    return tb.train(train_df, val_df, SMALL)


def test_probabilities_sum_to_one(trained):
    texts = pd.Series(["annual fee charged twice", "loan payoff quote wrong"])

    for model in (trained.product_model, trained.issue_model):
        probabilities = model.predict_proba(texts)
        assert probabilities.shape == (2, len(model.classes_))
        assert np.allclose(probabilities.sum(axis=1), 1.0)


def test_models_learn_an_easy_dataset(trained):
    assert trained.metrics["product"]["accuracy"] >= 0.95
    assert trained.metrics["issue"]["accuracy"] >= 0.95


def test_metadata_records_classes_dates_and_allowed_issues(trained):
    meta = trained.metadata

    assert meta["version"] == "baseline-v1"
    assert meta["products"] == ["Credit card", "Mortgage"]
    assert meta["issues"] == ["Billing dispute", "Fees", "Payoff"]
    assert meta["training_date_range"] == ["2026-01-01", "2026-01-20"]
    assert meta["allowed_issues_by_product"] == {
        "Credit card": ["Billing dispute", "Fees"],
        "Mortgage": ["Fees", "Payoff"],
    }


def test_metrics_include_confidence_and_confusion_matrix(trained):
    product = trained.metrics["product"]

    assert set(product) >= {"accuracy", "macro_f1", "per_class_f1", "confidence", "confusion_matrix"}
    assert product["confusion_matrix"]["labels"] == ["Credit card", "Mortgage"]
    assert sum(map(sum, product["confusion_matrix"]["matrix"])) == trained.metrics["rows"]
    assert 0.0 <= product["confidence"]["share_above_threshold"] <= 1.0


def test_saved_models_load_and_predict(trained, tmp_path):
    tb.save(trained, tmp_path)

    assert {p.name for p in tmp_path.iterdir()} == {
        "product.joblib",
        "issue.joblib",
        "metadata.json",
        "val_metrics.json",
    }

    model = joblib.load(tmp_path / "product.joblib")
    assert model.predict(pd.Series(["escrow fee added to my mortgage"]))[0] == "Mortgage"

    metadata = json.loads((tmp_path / "metadata.json").read_text())
    assert metadata["version"] == "baseline-v1"
