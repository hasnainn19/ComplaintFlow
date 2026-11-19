"""The fast TF-IDF baseline, loaded from the files written by scripts/train_baseline.py."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.pipeline import Pipeline

from pipeline.classifiers.base import Prediction
from pipeline.schemas import BaselineGuess, ProductIssuePair

# How many of the best allowed pairs each guess carries
TOP_PAIRS = 5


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

        # Every allowed product-issue pair as two parallel lists of model output positions,
        # so all pairs can be scored at once in predict_batch
        product_position = {name: i for i, name in enumerate(product_model.classes_)}
        issue_position = {name: i for i, name in enumerate(issue_model.classes_)}
        pairs = [
            (product_position[product], issue_position[issue])
            for product, issues in self.allowed_issues.items()
            for issue in issues
            if product in product_position and issue in issue_position
        ]
        self.pair_products = np.array([product for product, _ in pairs])
        self.pair_issues = np.array([issue for _, issue in pairs])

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

        Its confidence is the guess's combined confidence, the same one routing uses.
        The baseline gives no urgency and costs nothing to run.
        """

        guess = self.predict(narrative)

        return Prediction(
            product=guess.product,
            issue=guess.issue,
            confidence=guess.confidence,
            model=guess.model_version,
        )

    def predict(self, narrative: str) -> BaselineGuess:
        return self.predict_batch([narrative])[0]

    def predict_batch(self, narratives: list[str]) -> list[BaselineGuess]:
        """Classify many narratives at once, which is much faster than one at a time.

        The two models predict independently, so their top answers can form a pair
        never seen in training. Instead, every allowed pair is scored by product
        probability times issue probability, and the highest-scoring pair is chosen.
        """

        if not narratives:
            return []

        product_probs = self.product_model.predict_proba(narratives)
        issue_probs = self.issue_model.predict_proba(narratives)

        # One row per narrative, one column per allowed pair
        pair_scores = product_probs[:, self.pair_products] * issue_probs[:, self.pair_issues]
        ranked_pairs = np.argsort(-pair_scores, axis=1)[:, :TOP_PAIRS]

        guesses = []
        for row, top in enumerate(ranked_pairs):
            product_index = self.pair_products[top[0]]
            issue_index = self.pair_issues[top[0]]

            guesses.append(
                BaselineGuess(
                    product=self.product_model.classes_[product_index],
                    product_confidence=float(product_probs[row, product_index]),
                    issue=self.issue_model.classes_[issue_index],
                    issue_confidence=float(issue_probs[row, issue_index]),
                    model_version=self.version,
                    top_pairs=[self.pair_name(pair) for pair in top],
                )
            )

        return guesses

    def pair_name(self, pair: int) -> ProductIssuePair:
        return ProductIssuePair(
            product=self.product_model.classes_[self.pair_products[pair]],
            issue=self.issue_model.classes_[self.pair_issues[pair]],
        )

    def is_known_pair(self, guess: BaselineGuess) -> bool:
        """Whether the predicted product and issue were ever seen together in training.

        The two models predict independently, so they can disagree, for example
        a mortgage issue on a credit card complaint.
        """

        return guess.issue in self.allowed_issues.get(guess.product, set())
