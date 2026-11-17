"""Check that the training examples hold no complaint the model is evaluated on.

Usage (from the project root, with Postgres running):
    uv run python -m scripts.check_training_examples

Compares the IDs in training_examples with the validation split, the test split
and the evaluation sample (drawn from the test split). An example from any of
them would let the LLM see the answer to a complaint it is scored on. Exits with
status 1 if any are found.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from pipeline.config import get_settings
from pipeline.db import connect, training_example_ids

HELD_OUT_FILES = {
    "validation split": Path("data/processed/val.parquet"),
    "test split": Path("data/processed/test.parquet"),
    "evaluation sample": Path("data/processed/eval_sample_1000.parquet"),
}


def leaked_ids(saved: set[str], held_out: dict[str, set[str]]) -> dict[str, list[str]]:
    """For each held-out set, the saved example IDs that appear in it."""

    return {name: sorted(saved & ids) for name, ids in held_out.items()}


def read_ids(path: Path) -> set[str]:
    ids = pd.read_parquet(path, columns=["complaint_id"])["complaint_id"]

    return {str(complaint_id) for complaint_id in ids}


def main() -> None:
    with connect(get_settings()) as conn:
        saved = training_example_ids(conn)

    held_out = {name: read_ids(path) for name, path in HELD_OUT_FILES.items()}
    leaks = leaked_ids(saved, held_out)

    print(f"Training examples: {len(saved):,}")
    for name, ids in leaks.items():
        print(f"  also in the {name}: {len(ids):,}")
        for complaint_id in ids[:10]:
            print(f"    {complaint_id}")

    if any(leaks.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
