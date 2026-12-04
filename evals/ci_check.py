"""Check that the classifier still gives the answers of its saved evaluation run.

Usage (from the project root, with the model in CLASSIFIER_MODEL_DIR):
    uv run python -m evals.ci_check

Runs the classifier on the 200-complaint CI sample, the first 200 complaints of the
evaluation sample, and compares it with the newest saved classifier run on the same
complaints. Fails if product or issue accuracy is more than MAX_ACCURACY_DROP below
the saved run's, or if fewer than MIN_AGREEMENT of the answers match it. The model
runs on the CPU at full precision, so the same model and code give the same answers.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pandas as pd

from evals import metrics
from evals.run_evaluation import TEST_RESULTS_DIR, latest_classifier_result, run_classifier
from pipeline.classifier import Classifier
from pipeline.config import get_settings

CI_SAMPLE = Path("data/processed/test/ci_sample_200.parquet")

MAX_ACCURACY_DROP = 0.02
MIN_AGREEMENT = 0.98


def compare(rows: list[dict[str, Any]], saved_rows: list[dict[str, Any]]) -> dict[str, float]:
    """Accuracy of this run and of the saved run on the same complaints, and how often they agree."""

    saved_by_id = {row["complaint_id"]: row for row in saved_rows}

    missing = [row["complaint_id"] for row in rows if row["complaint_id"] not in saved_by_id]
    if missing:
        raise ValueError(f"{len(missing)} complaints are not in the saved run, e.g. {missing[0]}")

    saved = [saved_by_id[row["complaint_id"]] for row in rows]

    def accuracy(part: list[dict[str, Any]], field: str) -> float:
        return metrics.accuracy([row[f"true_{field}"] for row in part], [row[field] for row in part])

    agreeing = sum(
        (row["product"], row["issue"]) == (old["product"], old["issue"]) for row, old in zip(rows, saved)
    )

    return {
        "product_accuracy": accuracy(rows, "product"),
        "saved_product_accuracy": accuracy(saved, "product"),
        "issue_accuracy": accuracy(rows, "issue"),
        "saved_issue_accuracy": accuracy(saved, "issue"),
        "agreement": agreeing / len(rows),
    }


def failures(comparison: dict[str, float]) -> list[str]:
    """What, if anything, is worse than the saved run allows."""

    problems = []

    for field in ("product", "issue"):
        now, before = comparison[f"{field}_accuracy"], comparison[f"saved_{field}_accuracy"]
        if now < before - MAX_ACCURACY_DROP:
            problems.append(f"{field} accuracy fell from {before:.3f} to {now:.3f}")

    if comparison["agreement"] < MIN_AGREEMENT:
        problems.append(f"only {comparison['agreement']:.1%} of answers match the saved run")

    return problems


def main() -> None:
    sample = pd.read_parquet(CI_SAMPLE, columns=["complaint_id", "narrative", "product", "issue"])
    classifier = Classifier.load(get_settings().classifier_model_dir)

    saved_path = latest_classifier_result(TEST_RESULTS_DIR)
    saved_rows = json.loads(saved_path.read_text())["rows"]

    comparison = compare(run_classifier(sample, classifier), saved_rows)

    print(f"{len(sample)} complaints, compared with {saved_path.name}")
    for field in ("product", "issue"):
        now, before = comparison[f"{field}_accuracy"], comparison[f"saved_{field}_accuracy"]
        print(f"  {field + ' accuracy':<17} {now:.3f} (saved {before:.3f})")
    print(f"  {'same answers':<17} {comparison['agreement']:.1%}")

    problems = failures(comparison)
    for problem in problems:
        print(f"FAILED: {problem}")

    if problems:
        sys.exit(1)

    print("Passed")


if __name__ == "__main__":
    main()
