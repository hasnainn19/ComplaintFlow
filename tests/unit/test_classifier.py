"""Unit tests for pipeline/classifier.py, with stand-ins for the ONNX model and the tokenizer."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("onnxruntime")
pytest.importorskip("tokenizers")

from pipeline.classifier import Classifier, pair_label, split_pair  # noqa: E402

LABELS = [pair_label("Credit card", "Fees or interest"), pair_label("Mortgage", "Payoff")]


class StubTokenizer:
    def encode(self, text: str):
        return SimpleNamespace(ids=[1, 2, 3], attention_mask=[1, 1, 1])


class StubSession:
    """Returns the given label scores, and records what it was asked to run."""

    def __init__(self, logits: list[float]):
        self.logits = np.array([logits], dtype=np.float32)
        self.inputs = None

    def run(self, output_names, inputs):
        self.inputs = inputs

        return [self.logits]


def test_a_pair_label_splits_back_into_its_product_and_issue():
    label = pair_label("Credit card", "Fees or interest")

    assert split_pair(label) == ("Credit card", "Fees or interest")


def test_the_highest_scoring_pair_is_predicted_with_its_probability():
    session = StubSession([0.0, np.log(3.0)])
    classifier = Classifier(session, StubTokenizer(), LABELS)

    prediction = classifier.predict("my mortgage payoff was wrong")

    assert (prediction.product, prediction.issue) == ("Mortgage", "Payoff")
    # Scores of 1 and 3 after the exponential give probabilities of 0.25 and 0.75
    assert prediction.confidence == pytest.approx(0.75)


def test_the_model_gets_token_ids_and_the_attention_mask_as_one_row():
    session = StubSession([1.0, 0.0])

    Classifier(session, StubTokenizer(), LABELS).predict("a complaint")

    assert session.inputs["input_ids"].tolist() == [[1, 2, 3]]
    assert session.inputs["attention_mask"].tolist() == [[1, 1, 1]]
    assert session.inputs["input_ids"].dtype == np.int64
