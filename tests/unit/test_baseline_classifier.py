"""Unit tests for pipeline/classifiers/baseline.py, using a tiny model trained on the fly."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest

from pipeline.classifiers.base import Classifier
from pipeline.classifiers.baseline import BaselineClassifier
from pipeline.schemas import BaselineGuess
from scripts import train_baseline as tb

PAIRS = {
    ("Credit card", "Fees"): "annual fee charged twice on my card statement",
    ("Mortgage", "Payoff"): "loan payoff quote wrong mortgage closing",
}


def make_frame(rows_per_pair: int) -> pd.DataFrame:
    rows = []
    for i in range(rows_per_pair):
        for (product, issue), text in PAIRS.items():
            rows.append(
                {
                    "complaint_id": f"{product}-{i}",
                    "date_received": date(2026, 1, 1) + timedelta(days=i),
                    "narrative": f"{text} complaint number {i}",
                    "product": product,
                    "issue": issue,
                }
            )

    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def classifier(tmp_path_factory) -> BaselineClassifier:
    settings = tb.BaselineSettings(max_features=500, calibration_folds=2, n_jobs=1)
    trained = tb.train(make_frame(30), make_frame(5), settings)

    model_dir = tmp_path_factory.mktemp("baseline")
    tb.save(trained, model_dir)

    return BaselineClassifier.load(model_dir)


def test_predict_returns_a_guess_with_version(classifier):
    guess = classifier.predict("annual fee charged twice on my card")

    assert guess.product == "Credit card"
    assert guess.issue == "Fees"
    assert 0.5 < guess.product_confidence <= 1.0
    assert 0.5 < guess.issue_confidence <= 1.0
    assert guess.model_version == "baseline-v1"


def test_predict_batch_keeps_order(classifier):
    guesses = classifier.predict_batch(
        ["loan payoff quote wrong", "annual fee charged twice", "mortgage closing payoff"]
    )

    assert [g.product for g in guesses] == ["Mortgage", "Credit card", "Mortgage"]


def test_predict_batch_handles_empty_input(classifier):
    assert classifier.predict_batch([]) == []


def test_is_known_pair(classifier):
    def guess(product: str, issue: str) -> BaselineGuess:
        return BaselineGuess(
            product=product,
            product_confidence=0.9,
            issue=issue,
            issue_confidence=0.9,
            model_version="baseline-v1",
        )

    assert classifier.is_known_pair(guess("Credit card", "Fees"))
    assert not classifier.is_known_pair(guess("Credit card", "Payoff"))
    assert not classifier.is_known_pair(guess("Student loan", "Fees"))


def test_baseline_is_a_classifier(classifier):
    assert isinstance(classifier, Classifier)


def test_classify_matches_predict_with_the_lower_confidence(classifier):
    narrative = "annual fee charged twice on my card"
    guess = classifier.predict(narrative)

    prediction = classifier.classify(narrative)

    assert prediction.product == guess.product
    assert prediction.issue == guess.issue
    assert prediction.confidence == min(guess.product_confidence, guess.issue_confidence)
    assert prediction.model == "baseline-v1"
    assert prediction.urgency is None
    assert prediction.cost_usd == 0.0
