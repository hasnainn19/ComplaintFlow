"""Unit tests for scripts/train_classifier.py; skipped where the training group is not installed."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("torch")
pytest.importorskip("transformers")

from scripts import train_classifier as tt  # noqa: E402


def test_batches_cover_every_text_once():
    lengths = [5, 80, 12, 300, 7, 45, 120, 9, 60, 33]

    for shuffle in (False, True):
        batches = tt.length_sorted_batches(lengths, batch_size=3, shuffle=shuffle, seed=1)

        assert sorted(position for batch in batches for position in batch) == list(range(len(lengths)))
        assert all(len(batch) <= 3 for batch in batches)


def test_unshuffled_batches_group_texts_of_similar_length():
    lengths = [5, 300, 7, 280, 6, 290]

    batches = tt.length_sorted_batches(lengths, batch_size=3, shuffle=False)

    assert [sorted(lengths[p] for p in batch) for batch in batches] == [[5, 6, 7], [280, 290, 300]]


def test_shuffled_batches_change_with_the_seed():
    lengths = list(range(1000))

    first = tt.length_sorted_batches(lengths, batch_size=8, shuffle=True, seed=1)
    second = tt.length_sorted_batches(lengths, batch_size=8, shuffle=True, seed=2)

    assert first != second


@pytest.mark.parametrize(
    ("step", "expected"),
    [(0, 0.0), (5, 0.5), (10, 1.0), (55, 0.5), (100, 0.0)],
)
def test_learning_rate_warms_up_then_falls_to_zero(step, expected):
    assert tt.learning_rate_factor(step, warmup_steps=10, total_steps=100) == pytest.approx(expected)


def test_evaluate_scores_the_top_pair_against_the_true_labels():
    labels = [tt.pair_label("Credit card", "Fees or interest"), tt.pair_label("Mortgage", "Payoff")]
    probabilities = np.array([[0.9, 0.1], [0.3, 0.7], [0.6, 0.4]])
    val = pd.DataFrame(
        {
            "product": ["Credit card", "Mortgage", "Mortgage"],
            "issue": ["Fees or interest", "Payoff", "Payoff"],
        }
    )

    metrics = tt.evaluate(probabilities, labels, val)

    assert metrics["product_accuracy"] == pytest.approx(2 / 3)
    assert metrics["pair_accuracy"] == pytest.approx(2 / 3)
    assert metrics["mean_confidence"] == pytest.approx((0.9 + 0.7 + 0.6) / 3)
