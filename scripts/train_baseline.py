"""Train the baseline product and issue classifiers.

Usage (from the project root):
    uv run python -m scripts.train_baseline

Trains TF-IDF + logistic regression models with calibrated probabilities on
data/processed/train.parquet, measures them on val.parquet, and saves the
models, their metadata and the validation metrics to models/baseline/v1/.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.pipeline import Pipeline

PROCESSED_DIR = Path("data/processed")
MODEL_DIR = Path("models/baseline/v1")
VERSION = "baseline-v1"

# Confidence above which the pipeline trusts the baseline instead of asking the LLM.
# Reported here so the validation metrics show how many complaints it would cover.
ROUTING_THRESHOLD = 0.80


@dataclass
class BaselineSettings:
    """Model settings; changes are recorded in docs/decisions.md."""

    ngram_range: tuple[int, int] = (1, 2)
    max_features: int = 200_000
    sublinear_tf: bool = True
    max_iter: int = 2000
    calibration_method: str = "sigmoid"
    calibration_folds: int = 3
    n_jobs: int = -1


@dataclass
class TrainedBaseline:
    product_model: Pipeline
    issue_model: Pipeline
    metadata: dict
    metrics: dict = field(default_factory=dict)


def fit_vectorizer(texts: pd.Series, settings: BaselineSettings) -> TfidfVectorizer:
    vectorizer = TfidfVectorizer(
        ngram_range=settings.ngram_range,
        max_features=settings.max_features,
        sublinear_tf=settings.sublinear_tf,
    )

    return vectorizer.fit(texts)


def fit_classifier(
    vectorizer: TfidfVectorizer, features, labels: pd.Series, settings: BaselineSettings
) -> Pipeline:
    """Fit a calibrated logistic regression on pre-computed features.

    The vectorizer is fitted once and shared by both models to halve training
    time; it is bundled into each saved pipeline so a model can be loaded and
    used on raw text on its own.
    """

    classifier = CalibratedClassifierCV(
        LogisticRegression(class_weight="balanced", max_iter=settings.max_iter),
        method=settings.calibration_method,
        cv=settings.calibration_folds,
        n_jobs=settings.n_jobs,
    )
    classifier.fit(features, labels)

    return Pipeline([("tfidf", vectorizer), ("classifier", classifier)])


def allowed_issues_by_product(train: pd.DataFrame) -> dict[str, list[str]]:
    """Map each product to the issues seen with it in training."""

    pairs = train.groupby("product")["issue"].unique()

    return {product: sorted(issues) for product, issues in pairs.items()}


def confidence_summary(probabilities: np.ndarray, correct: np.ndarray, threshold: float) -> dict:
    """How often the top prediction clears the threshold, and how accurate those predictions are.

    Also reports mean confidence against accuracy in ten bins, to show whether
    a confidence of 0.9 really means about 90% correct.
    """

    top = probabilities.max(axis=1)
    above = top >= threshold

    bins = []
    edges = np.linspace(0.0, 1.0, 11)
    for low, high in zip(edges[:-1], edges[1:]):
        in_bin = (top >= low) & ((top < high) | (high == 1.0))
        if in_bin.any():
            bins.append(
                {
                    "range": [round(low, 1), round(high, 1)],
                    "count": int(in_bin.sum()),
                    "mean_confidence": round(float(top[in_bin].mean()), 4),
                    "accuracy": round(float(correct[in_bin].mean()), 4),
                }
            )

    return {
        "threshold": threshold,
        "share_above_threshold": round(float(above.mean()), 4),
        "accuracy_above_threshold": round(float(correct[above].mean()), 4) if above.any() else None,
        "accuracy_below_threshold": round(float(correct[~above].mean()), 4) if (~above).any() else None,
        "calibration_bins": bins,
    }


def evaluate(model: Pipeline, texts: pd.Series, labels: pd.Series, threshold: float) -> dict:
    probabilities = model.predict_proba(texts)
    classes = model.classes_
    predictions = classes[probabilities.argmax(axis=1)]
    correct = predictions == labels.to_numpy()

    return {
        "accuracy": round(float(accuracy_score(labels, predictions)), 4),
        "macro_f1": round(float(f1_score(labels, predictions, average="macro")), 4),
        "per_class_f1": dict(
            zip(
                classes.tolist(),
                np.round(f1_score(labels, predictions, average=None, labels=classes), 4).tolist(),
            )
        ),
        "confidence": confidence_summary(probabilities, correct, threshold),
        "confusion_matrix": {
            "labels": classes.tolist(),
            "matrix": confusion_matrix(labels, predictions, labels=classes).tolist(),
        },
    }


def train(
    train_df: pd.DataFrame,
    val_df: pd.DataFrame,
    settings: BaselineSettings | None = None,
) -> TrainedBaseline:
    settings = settings or BaselineSettings()

    vectorizer = fit_vectorizer(train_df["narrative"], settings)
    features = vectorizer.transform(train_df["narrative"])

    product_model = fit_classifier(vectorizer, features, train_df["product"], settings)
    issue_model = fit_classifier(vectorizer, features, train_df["issue"], settings)

    metadata = {
        "version": VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "training_date_range": [
            str(train_df["date_received"].min()),
            str(train_df["date_received"].max()),
        ],
        "train_rows": len(train_df),
        "val_rows": len(val_df),
        "products": product_model.classes_.tolist(),
        "issues": issue_model.classes_.tolist(),
        "allowed_issues_by_product": allowed_issues_by_product(train_df),
        "settings": asdict(settings),
        "sklearn_version": sklearn.__version__,
    }

    metrics = {
        "version": VERSION,
        "split": "validation",
        "rows": len(val_df),
        "product": evaluate(product_model, val_df["narrative"], val_df["product"], ROUTING_THRESHOLD),
        "issue": evaluate(issue_model, val_df["narrative"], val_df["issue"], ROUTING_THRESHOLD),
    }

    return TrainedBaseline(product_model, issue_model, metadata, metrics)


def save(trained: TrainedBaseline, model_dir: Path) -> None:
    model_dir.mkdir(parents=True, exist_ok=True)

    joblib.dump(trained.product_model, model_dir / "product.joblib")
    joblib.dump(trained.issue_model, model_dir / "issue.joblib")

    for name, content in [("metadata.json", trained.metadata), ("val_metrics.json", trained.metrics)]:
        (model_dir / name).write_text(json.dumps(content, indent=2) + "\n")


def print_confusion_matrix(confusion: dict) -> None:
    """Print rows as true labels and columns as predictions; columns are numbered to save width."""

    labels, matrix = confusion["labels"], confusion["matrix"]
    width = max(len(label) for label in labels)

    print(" " * (width + 5) + "".join(f"{i:>7}" for i in range(1, len(labels) + 1)))
    for i, (label, row) in enumerate(zip(labels, matrix), start=1):
        print(f"  {i:>2} {label:<{width}}" + "".join(f"{count:>7}" for count in row))


def print_report(metrics: dict) -> None:
    for target in ("product", "issue"):
        m = metrics[target]
        c = m["confidence"]

        print(f"\n{target.upper()}  accuracy {m['accuracy']:.3f}  macro-F1 {m['macro_f1']:.3f}")
        print(
            f"  confidence >= {c['threshold']}: {c['share_above_threshold']:.1%} of complaints, "
            f"accuracy {c['accuracy_above_threshold']}"
        )

    print("\nProduct F1 by class:")
    for label, score in sorted(metrics["product"]["per_class_f1"].items(), key=lambda kv: -kv[1]):
        print(f"  {score:.3f}  {label}")

    print("\nProduct confusion matrix (rows: true product, columns: predicted product):")
    print_confusion_matrix(metrics["product"]["confusion_matrix"])

    print("\nProduct calibration (mean confidence vs accuracy):")
    for b in metrics["product"]["confidence"]["calibration_bins"]:
        print(
            f"  {b['range'][0]:.1f}-{b['range'][1]:.1f}  n={b['count']:>6}  "
            f"confidence {b['mean_confidence']:.3f}  accuracy {b['accuracy']:.3f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    args = parser.parse_args()

    train_df = pd.read_parquet(args.processed_dir / "train.parquet")
    val_df = pd.read_parquet(args.processed_dir / "val.parquet")
    print(f"Training on {len(train_df):,} complaints, validating on {len(val_df):,}...")

    trained = train(train_df, val_df)
    save(trained, args.model_dir)

    print_report(trained.metrics)
    print(f"\nSaved models, metadata.json and val_metrics.json to {args.model_dir}")


if __name__ == "__main__":
    main()
