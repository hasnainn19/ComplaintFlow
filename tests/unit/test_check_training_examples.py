"""Unit tests for scripts/check_training_examples.py."""

from __future__ import annotations

from scripts.check_training_examples import leaked_ids


def test_no_overlap_finds_nothing():
    leaks = leaked_ids({"1", "2"}, {"test split": {"3", "4"}, "evaluation sample": {"3"}})

    assert leaks == {"test split": [], "evaluation sample": []}


def test_overlapping_ids_are_listed_per_held_out_set():
    leaks = leaked_ids({"1", "2", "3"}, {"test split": {"3", "2", "9"}, "evaluation sample": {"3"}})

    assert leaks == {"test split": ["2", "3"], "evaluation sample": ["3"]}
