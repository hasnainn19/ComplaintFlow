"""Unit tests for pipeline/classifiers/baseline.py, using a tiny model trained on the fly."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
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


def test_classify_matches_predict_with_the_combined_confidence(classifier):
    narrative = "annual fee charged twice on my card"
    guess = classifier.predict(narrative)

    prediction = classifier.classify(narrative)

    assert prediction.product == guess.product
    assert prediction.issue == guess.issue
    assert prediction.confidence == guess.confidence
    assert prediction.model == "baseline-v1"
    assert prediction.urgency is None
    assert prediction.cost_usd == 0.0


class FixedModel:
    """Stands in for a trained model: the same probabilities for every narrative."""

    def __init__(self, classes: list[str], probabilities: list[float]):
        self.classes_ = np.array(classes)
        self.probabilities = probabilities

    def predict_proba(self, narratives):
        return np.array([self.probabilities for _ in narratives])


def classifier_with(product_probs: list[float], issue_probs: list[float]) -> BaselineClassifier:
    metadata = {
        "version": "baseline-test",
        "allowed_issues_by_product": {"Credit card": ["Fees"], "Mortgage": ["Payoff"]},
    }

    return BaselineClassifier(
        product_model=FixedModel(["Credit card", "Mortgage"], product_probs),
        issue_model=FixedModel(["Fees", "Payoff", "Other"], issue_probs),
        metadata=metadata,
    )


def test_the_best_allowed_pair_is_chosen_over_the_two_top_answers():
    # The top answers alone would be Credit card + Payoff, a pair never seen in training.
    # Credit card + Fees scores 0.55 * 0.2 = 0.11; Mortgage + Payoff scores 0.45 * 0.7 = 0.315
    classifier = classifier_with(product_probs=[0.55, 0.45], issue_probs=[0.2, 0.7, 0.1])

    guess = classifier.predict("a complaint")

    assert (guess.product, guess.issue) == ("Mortgage", "Payoff")
    assert guess.product_confidence == pytest.approx(0.45)
    assert guess.issue_confidence == pytest.approx(0.7)
    assert classifier.is_known_pair(guess)


def test_top_answers_are_kept_when_they_form_an_allowed_pair():
    classifier = classifier_with(product_probs=[0.8, 0.2], issue_probs=[0.6, 0.3, 0.1])

    guess = classifier.predict("a complaint")

    assert (guess.product, guess.issue) == ("Credit card", "Fees")
    assert (guess.product_confidence, guess.issue_confidence) == pytest.approx((0.8, 0.6))


def test_an_issue_allowed_for_no_product_is_never_chosen():
    # "Other" has the highest probability but belongs to no allowed pair
    classifier = classifier_with(product_probs=[0.6, 0.4], issue_probs=[0.2, 0.2, 0.6])

    assert classifier.predict("a complaint").issue != "Other"


def test_top_pairs_are_the_allowed_pairs_best_first():
    # Mortgage + Payoff scores 0.315 and Credit card + Fees 0.11; Other is allowed for no product
    classifier = classifier_with(product_probs=[0.55, 0.45], issue_probs=[0.2, 0.7, 0.1])

    guess = classifier.predict("a complaint")

    assert [(pair.product, pair.issue) for pair in guess.top_pairs] == [
        ("Mortgage", "Payoff"),
        ("Credit card", "Fees"),
    ]
