"""Run one evaluation and save its results.

Usage (from the project root):
    uv run python -m evals.run --config evals/configs/baseline.yaml
    uv run python -m evals.run --config evals/configs/llm.yaml --limit 20
    uv run python -m evals.run --config evals/configs/hybrid.yaml

LLM runs need Postgres running with the training examples loaded, and LLM_API_KEY set.
Hybrid runs make no calls: they combine the latest saved baseline and LLM runs.

Classifies a fixed sample of held-out complaints, scores the answers against the
true CFPB labels, and saves one JSON file in evals/results/: the config, the git
commit, the metrics, and one row per complaint.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

import openai
import pandas as pd

from evals import hybrid, metrics
from evals.config import EvalConfig, load_config
from pipeline.classifiers.baseline import BaselineClassifier
from pipeline.classifiers.llm import LLMAnswer, LLMClassifier, load_allowed_issues
from pipeline.config import get_settings
from pipeline.db import connect, similar_examples
from pipeline.embeddings import Embedder
from pipeline.llm_client import OpenAIClient
from pipeline.openai_api import TEMPORARY_ERRORS, OpenAIUnavailable
from pipeline.schemas import ProductIssuePair

if TYPE_CHECKING:
    from pipeline.classifier import Classifier

RESULTS_DIR = Path("evals/results")

# Stands in for the product and issue of a complaint with no valid answer, so it scores as wrong
NO_ANSWER = "(no answer)"

# Normal replies take 1 to 3 seconds, so a request with no reply after this is treated as stuck
REQUEST_TIMEOUT_SECONDS = 15

# A complaint that hits a temporary OpenAI error waits and tries again, up to MAX_WAITS times.
# A rate limit waits as long as OpenAI suggests, at most RATE_LIMIT_WAIT_SECONDS; a timeout,
# dropped connection or server error usually clears at once, so it waits only briefly.
RATE_LIMIT_WAIT_SECONDS = 20
RETRY_WAIT_SECONDS = 2
MAX_WAITS = 10

PROGRESS_EVERY = 50


def load_sample(config: EvalConfig) -> pd.DataFrame:
    columns = ["complaint_id", "narrative", "product", "issue"]
    sample = pd.read_parquet(config.sample_file, columns=columns)

    return sample.head(config.limit) if config.limit else sample


def run_baseline(sample: pd.DataFrame, classifier: BaselineClassifier) -> list[dict[str, Any]]:
    """One row per complaint with the baseline's answer and how long it took."""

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
                "product_confidence": guess.product_confidence,
                "issue_confidence": guess.issue_confidence,
                "status": "done",
                "review_reason": None,
                "cost_usd": 0.0,
                "latency_ms": latency_ms,
            }
        )

    return rows


def run_classifier(sample: pd.DataFrame, classifier: Classifier) -> list[dict[str, Any]]:
    """One row per complaint with the classifier's answer and how long it took."""

    rows = []
    for complaint in sample.to_dict("records"):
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


class Progress:
    """Counts finished complaints across threads and prints every PROGRESS_EVERY."""

    def __init__(self, total: int):
        self.total = total
        self.done = 0
        self.lock = threading.Lock()

    def tick(self) -> None:
        with self.lock:
            self.done += 1
            if self.done % PROGRESS_EVERY == 0:
                print(f"  classified {self.done:,} of {self.total:,}")


def run_llm(
    sample: pd.DataFrame,
    classifier: LLMClassifier,
    confidence_threshold: float,
    concurrency: int = 1,
    sleep: Callable[[float], None] = time.sleep,
    baseline_pairs: dict[str, list[ProductIssuePair]] | None = None,
) -> list[dict[str, Any]]:
    """One row per complaint with the LLM's answer, what it cost and how long it took.

    Answers below the confidence threshold count as sent to review, as do answers
    still invalid after the classifier's retry; those have no product or issue.

    baseline_pairs holds the baseline's top pairs by complaint ID, offered to the LLM
    as options as in the LLM worker.

    Up to `concurrency` complaints are classified at once. The classifier, its
    OpenAI client and its database connection are shared by the threads.
    """

    complaints = sample.to_dict("records")
    progress = Progress(total=len(complaints))

    def classify_one(complaint: dict[str, Any]) -> dict[str, Any]:
        pairs = (baseline_pairs or {}).get(str(complaint["complaint_id"]), [])

        started = time.perf_counter()
        answer = answer_with_waits(classifier, complaint, sleep, pairs)
        latency_ms = (time.perf_counter() - started) * 1000

        progress.tick()

        return llm_row(complaint, answer, confidence_threshold, latency_ms)

    pool = ThreadPoolExecutor(max_workers=concurrency)
    try:
        # map returns the rows in the same order as the complaints
        return list(pool.map(classify_one, complaints))
    except OpenAIUnavailable:
        # The complaints not yet started would fail the same way, so they are dropped
        pool.shutdown(wait=True, cancel_futures=True)
        raise
    finally:
        pool.shutdown(wait=True)


def answer_with_waits(
    classifier: LLMClassifier,
    complaint: dict[str, Any],
    sleep: Callable[[float], None],
    baseline_pairs: list[ProductIssuePair] | None = None,
) -> LLMAnswer:
    """The classifier's answer, waiting and trying again after a temporary OpenAI error."""

    baseline_pairs = baseline_pairs or []

    for attempt in range(1, MAX_WAITS + 1):
        try:
            return classifier.answer(complaint["narrative"], baseline_pairs)
        except TEMPORARY_ERRORS as error:
            seconds = wait_seconds(error)
            print(
                f"  {complaint['complaint_id']}: {type(error).__name__} "
                f"(attempt {attempt} of {MAX_WAITS}), waiting {seconds:.1f}s"
            )
            sleep(seconds)

    # Last try: if the error has not cleared, it is raised
    return classifier.answer(complaint["narrative"], baseline_pairs)


def wait_seconds(error: Exception) -> float:
    """How long to wait before trying again after this temporary error."""

    if not isinstance(error, openai.RateLimitError):
        return RETRY_WAIT_SECONDS

    # OpenAI says how long until enough of the per-minute limit frees up; one extra
    # second keeps the retry from arriving a moment too early
    suggested = suggested_wait(error)
    if suggested is None:
        return RATE_LIMIT_WAIT_SECONDS

    return min(suggested + 1, RATE_LIMIT_WAIT_SECONDS)


def suggested_wait(error: openai.RateLimitError) -> float | None:
    """The wait in seconds from the reply's retry-after headers, or None if there is none."""

    headers = error.response.headers

    for header, divisor in (("retry-after-ms", 1000), ("retry-after", 1)):
        try:
            return float(headers[header]) / divisor
        except (KeyError, ValueError):
            continue

    return None


def llm_row(
    complaint: dict[str, Any], answer: LLMAnswer, confidence_threshold: float, latency_ms: float
) -> dict[str, Any]:
    classification = answer.classification

    if classification is None:
        status, reason = "needs_review", "invalid_output"
    elif classification.confidence < confidence_threshold:
        status, reason = "needs_review", "low_llm_confidence"
    else:
        status, reason = "done", None

    return {
        "complaint_id": str(complaint["complaint_id"]),
        "true_product": complaint["product"],
        "true_issue": complaint["issue"],
        "product": classification.product if classification else None,
        "issue": classification.issue if classification else None,
        "llm_confidence": classification.confidence if classification else None,
        "urgency": classification.urgency if classification else None,
        "urgency_reason": classification.urgency_reason if classification else None,
        "summary": classification.summary if classification else None,
        "status": status,
        "review_reason": reason,
        "error": answer.last_error,
        "input_tokens": answer.input_tokens,
        "output_tokens": answer.output_tokens,
        "cost_usd": answer.cost_usd,
        "latency_ms": latency_ms,
    }


def score(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The metrics for a run, from its rows. Every approach's rows share these fields."""

    true_products = [row["true_product"] for row in rows]
    products = [row["product"] or NO_ANSWER for row in rows]
    true_issues = [row["true_issue"] for row in rows]
    issues = [row["issue"] or NO_ANSWER for row in rows]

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


def build_result(
    config: EvalConfig, rows: list[dict[str, Any]], sources: dict[str, Any] | None = None
) -> dict[str, Any]:
    """The saved form of a run. `sources` names the saved runs a hybrid result was built from."""

    result = {
        "name": config.name,
        "approach": config.approach,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git": git_commit(),
        "config": config.model_dump(mode="json"),
        "sample_size": len(rows),
        "metrics": score(rows),
        "rows": sorted(rows, key=lambda row: row["complaint_id"]),
    }
    if sources:
        result["sources"] = sources

    return result


def latest_result(name: str, results_dir: Path = RESULTS_DIR) -> Path:
    """The newest saved run of the named config; the time in each file name sorts in order."""

    paths = sorted(results_dir.glob(f"{name}-*.json"))
    if not paths:
        raise FileNotFoundError(f"No saved run of {name!r} in {results_dir}")

    return paths[-1]


def run_hybrid(
    config: EvalConfig, results_dir: Path = RESULTS_DIR
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The hybrid rows, and a record of the two saved runs they came from."""

    sources = {}
    rows_by_source = {}
    for role, name in (("baseline", config.baseline_source), ("llm", config.llm_source)):
        path = latest_result(name, results_dir)
        saved = json.loads(path.read_text())

        sources[role] = {"file": path.name, "git": saved["git"]}
        rows_by_source[role] = saved["rows"]

    rows = hybrid.combine(
        rows_by_source["baseline"],
        rows_by_source["llm"],
        load_allowed_issues(config.baseline_model_dir),
        config.baseline_threshold,
        config.llm_confidence_threshold,
    )

    return rows, sources


def save_result(result: dict[str, Any], results_dir: Path = RESULTS_DIR) -> Path:
    """Write the result as <name>-<time>.json; the time in the name keeps every run."""

    results_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromisoformat(result["created_at"]).strftime("%Y-%m-%dT%H-%M-%SZ")
    path = results_dir / f"{result['name']}-{stamp}.json"

    path.write_text(json.dumps(result, indent=2))

    return path


def classify(config: EvalConfig, sample: pd.DataFrame) -> list[dict[str, Any]]:
    if config.approach == "classifier":
        # Imported here so the other approaches run without onnxruntime installed
        from pipeline.classifier import Classifier

        classifier = Classifier.load(config.classifier_model_dir, config.classifier_model_file)

        return run_classifier(sample, classifier)

    baseline = BaselineClassifier.load(config.baseline_model_dir)

    if config.approach == "baseline":
        return run_baseline(sample, baseline)

    guesses = baseline.predict_batch(sample["narrative"].tolist())
    baseline_pairs = {
        str(complaint_id): guess.top_pairs for complaint_id, guess in zip(sample["complaint_id"], guesses)
    }

    settings = get_settings()
    api_key = settings.llm_api_key.get_secret_value() if settings.llm_api_key else None

    with connect(settings) as conn:
        classifier = LLMClassifier(
            client=OpenAIClient(api_key, config.llm_model, timeout=REQUEST_TIMEOUT_SECONDS),
            embedder=Embedder(api_key, timeout=REQUEST_TIMEOUT_SECONDS),
            find_similar=lambda embedding: similar_examples(conn, embedding, config.few_shot_k),
            allowed_issues=load_allowed_issues(config.baseline_model_dir),
        )

        return run_llm(
            sample,
            classifier,
            config.llm_confidence_threshold,
            config.concurrency,
            baseline_pairs=baseline_pairs,
        )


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

    sources = None

    if config.approach == "hybrid":
        rows, sources = run_hybrid(config)
        print(f"Combined {sources['baseline']['file']} and {sources['llm']['file']}")
    else:
        sample = load_sample(config)
        print(f"Running {config.name} on {len(sample):,} complaints...")

        try:
            rows = classify(config, sample)
        except OpenAIUnavailable as error:
            # Saving a run of unanswered complaints would measure the account, not the LLM
            raise SystemExit(f"Stopped, nothing saved: {error}") from error

    result = build_result(config, rows, sources)
    path = save_result(result)

    scores = result["metrics"]
    print(
        f"Product accuracy {scores['product_accuracy']:.3f}, issue macro-F1 {scores['issue_macro_f1']:.3f}, "
        f"cost per 1,000 ${scores['cost_per_1000_usd']:.4f}, median {scores['median_ms']:.1f} ms, "
        f"review rate {scores['review_rate']:.3f}"
    )
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
