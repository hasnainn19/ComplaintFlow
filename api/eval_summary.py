"""Reads the saved evaluation runs in evals/results/ into the summary the results page shows."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

RESULTS_DIR = Path(__file__).parents[1] / "evals" / "results"

# The approaches are compared on test runs, the final scores; the threshold is chosen
# from sweeps over validation runs
TEST_RUNS = Path("classifications") / "test"
THRESHOLD_TUNING = Path("threshold_tuning")

# Every approach compared on the same evaluation sample, in the order they were tried,
# keyed by the name its result files start with
APPROACHES = {
    "baseline": "TF-IDF and logistic regression",
    "llm": "LLM with 5 similar examples (GPT-6 Luna)",
    "hybrid": "Hybrid: TF-IDF, then the LLM when unsure",
    "classifier": "Fine-tuned ModernBERT (ONNX, CPU)",
}

IN_USE = "classifier"

APPROACH_METRICS = [
    "product_accuracy",
    "issue_accuracy",
    "issue_macro_f1",
    "cost_per_1000_usd",
    "median_ms",
    "p95_ms",
]


def newest(paths: list[Path]) -> Path | None:
    """The newest of a run's saved files; the time in each name sorts in order."""

    return max(paths, default=None)


def approach_summary(name: str, path: Path) -> dict[str, Any]:
    saved = json.loads(path.read_text())

    return {
        "approach": name,
        "label": APPROACHES[name],
        "in_use": name == IN_USE,
        "sample_size": saved["sample_size"],
        "run_at": saved["created_at"],
        **{metric: saved["metrics"][metric] for metric in APPROACH_METRICS},
    }


def confusion_summary(path: Path) -> dict[str, Any]:
    """The product confusion matrix of a saved run: matrix[i][j] counts true labels[i] chosen as labels[j]."""

    return json.loads(path.read_text())["metrics"]["product_confusion"]


def threshold_summary(path: Path) -> dict[str, Any]:
    saved = json.loads(path.read_text())

    return {
        "current_threshold": saved["current_threshold"],
        "rows": saved["results"],
    }


@lru_cache
def load_summary(results_dir: Path = RESULTS_DIR) -> dict[str, Any]:
    """Every approach's newest run, the product confusion matrix of the approach in use,
    and the newest confidence threshold sweep.

    An approach without a saved run is left out; the matrix and the sweep are None if there is none.
    Read once per process: the files only change with a new deployment.
    """

    approaches = []
    in_use_run = None
    for name in APPROACHES:
        path = newest(list((results_dir / TEST_RUNS).glob(f"{name}-*.json")))
        if path is not None:
            approaches.append(approach_summary(name, path))
            if name == IN_USE:
                in_use_run = path

    sweep = newest(list((results_dir / THRESHOLD_TUNING).glob("confidence-threshold-*/results.json")))

    return {
        "approaches": approaches,
        "product_confusion": confusion_summary(in_use_run) if in_use_run else None,
        "confidence_threshold": threshold_summary(sweep) if sweep else None,
    }
