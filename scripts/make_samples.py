"""Pick the real complaints the demo site can send through the pipeline with one click.

Usage (from the project root):
    uv run python -m scripts.make_samples

Draws complaints from data/processed/test.parquet that are not in the evaluation
sample, keeping ones short enough to read on a card, and writes them with their
true CFPB product and issue to api/samples.json, which the API reads.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

TEST_FILE = Path("data/processed/test.parquet")
EVAL_SAMPLE_FILE = Path("data/processed/eval_sample_1000.parquet")
OUTPUT = Path("api/samples.json")

SAMPLE_COUNT = 200
MIN_CHARS = 300
MAX_CHARS = 1500
SEED = 42


def pick_samples(
    test: pd.DataFrame, exclude_ids: set[str], count: int = SAMPLE_COUNT, seed: int = SEED
) -> list[dict[str, Any]]:
    """A fixed random choice of readable complaints, leaving out the evaluation sample."""

    lengths = test["narrative"].str.len()
    eligible = test[
        ~test["complaint_id"].astype(str).isin(exclude_ids)
        & lengths.between(MIN_CHARS, MAX_CHARS)
    ]

    chosen = eligible.sample(n=min(count, len(eligible)), random_state=seed).sort_values("complaint_id")

    # Missing values come back from parquet as NaN, which JSON cannot hold, and some
    # states are blank; both are saved as null
    chosen = chosen.astype(object).where(chosen.notna() & (chosen != ""), None)

    return [
        {
            "narrative": row["narrative"],
            "company": row["company"],
            "state": row["state"],
            "product": row["product"],
            "issue": row["issue"],
        }
        for row in chosen.to_dict("records")
    ]


def main() -> None:
    test = pd.read_parquet(TEST_FILE)
    eval_ids = set(pd.read_parquet(EVAL_SAMPLE_FILE, columns=["complaint_id"])["complaint_id"].astype(str))

    samples = pick_samples(test, eval_ids)

    OUTPUT.write_text(json.dumps(samples, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(samples)} complaints to {OUTPUT}")


if __name__ == "__main__":
    main()
