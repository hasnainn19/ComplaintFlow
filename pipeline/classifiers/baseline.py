"""The fast TF-IDF baseline, loaded from the files written by scripts/train_baseline.py."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
from sklearn.pipeline import Pipeline

from pipeline.classifiers.base import Prediction
from pipeline.schemas import BaselineGuess


class BaselineClassifier:
    """Predicts a product and issue with a confidence for each.

    Loading the models takes a few seconds, so create one instance per process
    and reuse it for every complaint.
    """

    def __init__(self, product_model: Pipeline, issue_model: Pipeline, metadata: dict):
        self.product_model = product_model
        self.issue_model = issue_model
        self.metadata = metadata

        self.version: str = metadata["version"]
        self.allowed_issues = {
            product: set(issues) for product, issues in metadata["allowed_issues_by_product"].items()
        }

    @classmethod
    def load(cls, model_dir: str | Path) -> BaselineClassifier:
        model_dir = Path(model_dir)

        return cls(
            product_model=joblib.load(model_dir / "product.joblib"),
            issue_model=joblib.load(model_dir / "issue.joblib"),
            metadata=json.loads((model_dir / "metadata.json").read_text()),
        )

    def classify(self, narrative: str) -> Prediction:
        """The baseline's answer in the shape shared by all classifiers.

        Its confidence is the lower of the product and issue confidence, since both
        must be right. The baseline gives no urgency and costs nothing to run.
        """

        guess = self.predict(narrative)

        return Prediction(
            product=guess.product,
            issue=guess.issue,
            confidence=min(guess.product_confidence, guess.issue_confidence),
            model=guess.model_version,
        )

    def predict(self, narrative: str) -> BaselineGuess:
        return self.predict_batch([narrative])[0]

    def predict_batch(self, narratives: list[str]) -> list[BaselineGuess]:
        """Classify many narratives at once, which is much faster than one at a time."""

        if not narratives:
            return []

        product_probs = self.product_model.predict_proba(narratives)
        issue_probs = self.issue_model.predict_proba(narratives)

        guesses = []
        for product_row, issue_row in zip(product_probs, issue_probs):
            product_index = product_row.argmax()
            issue_index = issue_row.argmax()

            guesses.append(
                BaselineGuess(
                    product=self.product_model.classes_[product_index],
                    product_confidence=float(product_row[product_index]),
                    issue=self.issue_model.classes_[issue_index],
                    issue_confidence=float(issue_row[issue_index]),
                    model_version=self.version,
                )
            )

        return guesses

    def is_known_pair(self, guess: BaselineGuess) -> bool:
        """Whether the predicted product and issue were ever seen together in training.

        The two models predict independently, so they can disagree, for example
        a mortgage issue on a credit card complaint.
        """

        return guess.issue in self.allowed_issues.get(guess.product, set())
