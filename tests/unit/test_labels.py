"""Unit tests for pipeline/labels.py."""

from __future__ import annotations

import json

from pipeline.labels import load_pairs, pair_label, split_pair


def test_a_pair_label_splits_back_into_its_product_and_issue():
    label = pair_label("Credit card", "Fees or interest")

    assert split_pair(label) == ("Credit card", "Fees or interest")


def test_pairs_are_read_from_the_model_metadata(tmp_path):
    labels = [pair_label("Credit card", "Fees or interest"), pair_label("Mortgage", "Payoff")]
    (tmp_path / "metadata.json").write_text(json.dumps({"version": "classifier-v1", "labels": labels}))

    assert load_pairs(tmp_path) == [("Credit card", "Fees or interest"), ("Mortgage", "Payoff")]
