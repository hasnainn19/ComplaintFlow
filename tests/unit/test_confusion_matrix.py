"""Unit tests for evals/confusion_matrix.py, on a hand-made confusion matrix."""

from __future__ import annotations

import pytest

from evals import confusion_matrix as cm

CONFUSION = {
    "labels": ["Checking or savings account", "Credit card", "Mortgage"],
    "matrix": [
        [8, 2, 0],
        [1, 9, 0],
        [0, 0, 0],
    ],
}


def test_row_shares_divide_each_count_by_its_row_and_leave_an_empty_row_at_zero():
    shares = cm.row_shares(CONFUSION["matrix"])

    assert shares[0] == [0.8, 0.2, 0.0]
    assert shares[1] == [0.1, 0.9, 0.0]
    assert shares[2] == [0.0, 0.0, 0.0]


def test_top_confusions_list_only_mistakes_largest_first():
    mistakes = cm.top_confusions(CONFUSION)

    assert mistakes == [
        (2, "Checking or savings account", "Credit card"),
        (1, "Credit card", "Checking or savings account"),
    ]


def test_long_product_names_are_shortened_and_others_kept():
    assert cm.short_name("Checking or savings account") == "Checking or savings"
    assert cm.short_name("Mortgage") == "Mortgage"


def test_chart_is_saved(tmp_path):
    pytest.importorskip("matplotlib")
    path = tmp_path / "confusion.png"

    cm.plot_confusion(CONFUSION, 20, path)

    assert path.stat().st_size > 0
