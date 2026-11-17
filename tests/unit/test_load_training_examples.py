"""Unit tests for the sampling in scripts/load_training_examples.py."""

from __future__ import annotations

import pandas as pd

from scripts import load_training_examples as lte


def make_frame(rows_per_issue: dict[str, int]) -> pd.DataFrame:
    rows = []
    for issue, count in rows_per_issue.items():
        for i in range(count):
            rows.append({"complaint_id": f"{issue}-{i}", "issue": issue, "narrative": "text"})

    return pd.DataFrame(rows)


def test_sample_keeps_issues_in_proportion():
    df = make_frame({"Common": 8000, "Less common": 2000})

    sample = lte.stratified_sample(df, size=1000)

    counts = sample["issue"].value_counts()
    assert counts["Common"] == 800
    assert counts["Less common"] == 200


def test_rare_issues_keep_a_minimum_number_of_examples():
    df = make_frame({"Common": 9900, "Rare": 100})

    sample = lte.stratified_sample(df, size=1000)

    # In proportion, Rare would get 10
    assert sample["issue"].value_counts()["Rare"] == lte.MIN_PER_ISSUE


def test_issues_smaller_than_the_minimum_keep_every_row():
    df = make_frame({"Common": 9990, "Very rare": 10})

    sample = lte.stratified_sample(df, size=1000)

    assert sample["issue"].value_counts()["Very rare"] == 10


def test_same_seed_gives_the_same_sample():
    df = make_frame({"Common": 8000, "Less common": 2000})

    first = lte.stratified_sample(df, size=1000)
    second = lte.stratified_sample(df, size=1000)

    assert first["complaint_id"].tolist() == second["complaint_id"].tolist()


def test_asking_for_more_than_there_is_returns_everything():
    df = make_frame({"Common": 30, "Less common": 20})

    assert len(lte.stratified_sample(df, size=1000)) == 50
