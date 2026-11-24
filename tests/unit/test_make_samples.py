"""Unit tests for scripts/make_samples.py."""

from __future__ import annotations

import numpy as np
import pandas as pd

from scripts.make_samples import MAX_CHARS, MIN_CHARS, pick_samples


def complaints(count: int, chars: int = 500) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "complaint_id": [str(i) for i in range(count)],
            "narrative": ["x" * chars] * count,
            "company": ["EXAMPLE BANK"] * count,
            "state": [None] * count,
            "product": ["Credit card"] * count,
            "issue": ["Fees or interest"] * count,
            "tags": [np.array([])] * count,
        }
    )


def test_picks_the_requested_number_with_their_labels():
    samples = pick_samples(complaints(50), exclude_ids=set(), count=10)

    assert len(samples) == 10
    assert samples[0] == {
        "narrative": "x" * 500,
        "company": "EXAMPLE BANK",
        "state": None,
        "product": "Credit card",
        "issue": "Fees or interest",
    }


def test_leaves_out_the_evaluation_sample():
    test = complaints(4)
    test["narrative"] = [f"{i}" * 500 for i in range(4)]

    samples = pick_samples(test, exclude_ids={"0", "1"}, count=10)

    assert sorted(sample["narrative"][0] for sample in samples) == ["2", "3"]


def test_leaves_out_narratives_too_short_or_too_long_for_a_card():
    test = pd.concat([complaints(1, MIN_CHARS - 1), complaints(1, MAX_CHARS + 1), complaints(1, 500)])
    test["complaint_id"] = ["a", "b", "c"]

    [sample] = pick_samples(test, exclude_ids=set(), count=10)

    assert len(sample["narrative"]) == 500


def test_the_same_seed_picks_the_same_complaints():
    test = complaints(100)
    test["narrative"] = [f"{i:03d}" + "x" * 400 for i in range(100)]

    assert pick_samples(test, set(), count=5, seed=1) == pick_samples(test, set(), count=5, seed=1)


def test_blank_and_missing_values_become_null():
    test = complaints(2)
    test["state"] = ["", float("nan")]

    samples = pick_samples(test, exclude_ids=set(), count=10)

    assert [sample["state"] for sample in samples] == [None, None]
