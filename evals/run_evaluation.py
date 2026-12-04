"""Run one evaluation and save its results.

Usage (from the project root):
    uv run python -m evals.run_evaluation --config evals/configs/classifier-test.yaml
    uv run python -m evals.run_evaluation --config evals/configs/classifier-test.yaml --limit 50

Classifies a fixed sample of held-out complaints, scores the answers against the
true CFPB labels, and saves one JSON file in evals/results/classifications/<split>/,
the split the sample comes from: the config, the git commit, the metrics, and one row per complaint.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from evals import metrics
from evals.config import EvalConfig, load_config
from pipeline.classifier import Classifier

RESULTS_DIR = Path("evals/results")

# Every saved run, one row per complaint: validation runs are for choosing settings,
# test runs give the final scores
CLASSIFICATIONS_DIR = RESULTS_DIR / "classifications"
VALIDATION_RESULTS_DIR = CLASSIFICATIONS_DIR / "validation"
TEST_RESULTS_DIR = CLASSIFICATIONS_DIR / "test"


def load_sample(config: EvalConfig) -> pd.DataFrame:
    columns = ["complaint_id", "narrative", "product", "issue"]
    sample = pd.read_parquet(config.sample_file, columns=columns)

    return sample.head(config.limit) if config.limit else sample


def run_classifier(sample: pd.DataFrame, classifier: Classifier) -> list[dict[str, Any]]:
    """One row per complaint with the classifier's answer and how long it took."""

    rows = []
    for complaint in sample.to_dict("records"):
        # One complaint at a time rather than in a batch, so latency is per complaint as in the worker
        started = time.perf_counter()
        guess = classifier.predict(complaint["narrative"])
        latency_ms = (time.perf_counter() - started) * 1000

        rows.append(
            {
                "complaint_id": str(complaint["complaint_id"]),
                "true_product": complaint["product"],
                "true_issue": complaint["issue"],
                "product": guess.product,
                "issue": guess.issue,
                "confidence": guess.confidence,
                "status": "done",
                "review_reason": None,
                "cost_usd": 0.0,
                "latency_ms": latency_ms,
            }
        )

    return rows


def score(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The metrics for a run, from its rows."""

    true_products = [row["true_product"] for row in rows]
    products = [row["product"] for row in rows]
    true_issues = [row["true_issue"] for row in rows]
    issues = [row["issue"] for row in rows]

    return {
        "product_accuracy": metrics.accuracy(true_products, products),
        "issue_accuracy": metrics.accuracy(true_issues, issues),
        "issue_macro_f1": metrics.macro_f1(true_issues, issues),
        "cost_per_1000_usd": metrics.cost_per_1000([row["cost_usd"] for row in rows]),
        **metrics.latency_percentiles([row["latency_ms"] for row in rows]),
        "review_rate": metrics.review_rate([row["status"] for row in rows]),
        "review_reasons": metrics.review_reason_rates([row["review_reason"] for row in rows]),
        "product_confusion": metrics.confusion(true_products, products),
        "issue_confusion": metrics.confusion(true_issues, issues),
    }


def git_commit() -> dict[str, Any]:
    """The commit the code ran on, and whether it had uncommitted changes."""

    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    changes = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout

    return {"commit": commit or None, "uncommitted_changes": bool(changes.strip())}


def build_result(config: EvalConfig, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The saved form of a run."""

    return {
        "name": config.name,
        "approach": config.approach,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git": git_commit(),
        "config": config.model_dump(mode="json"),
        "sample_size": len(rows),
        "metrics": score(rows),
        "rows": sorted(rows, key=lambda row: row["complaint_id"]),
    }


def latest_classifier_result(results_dir: Path) -> Path:
    """The newest saved classifier run; the time in each file name sorts in order."""

    paths = sorted(results_dir.glob("classifier-*.json"))
    if not paths:
        raise FileNotFoundError(f"No saved classifier run in {results_dir}")

    return paths[-1]


def save_result(result: dict[str, Any], results_dir: Path) -> Path:
    """Write the result as <name>-<time>.json; the time in the name keeps every run."""

    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromisoformat(result["created_at"]).strftime("%Y-%m-%dT%H-%M-%SZ")
    path = results_dir / f"{result['name']}-{stamp}.json"

    path.write_text(json.dumps(result, indent=2))

    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument(
        "--limit", type=int, default=None, help="classify only the first this many complaints"
    )
    args = parser.parse_args()

    config = load_config(args.config)
    if args.limit:
        config = config.model_copy(update={"limit": args.limit})

    sample = load_sample(config)
    print(f"Running {config.name} on {len(sample):,} complaints...")

    classifier = Classifier.load(config.classifier_model_dir, config.classifier_model_file)
    rows = run_classifier(sample, classifier)

    result = build_result(config, rows)
    path = save_result(result, CLASSIFICATIONS_DIR / config.split)

    scores = result["metrics"]
    print(
        f"Product accuracy {scores['product_accuracy']:.3f}, issue accuracy {scores['issue_accuracy']:.3f}, "
        f"issue macro-F1 {scores['issue_macro_f1']:.3f}, median {scores['median_ms']:.1f} ms"
    )
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
