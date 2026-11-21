"""The complaint classifier: a fine-tuned transformer that picks each complaint's product and issue.

Runs the ONNX model written by scripts/export_classifier.py with onnxruntime and
tokenizers, not PyTorch, so it stays small enough for a worker container and runs on a CPU.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

# Joins a product and an issue into one label; neither contains it
PAIR_SEPARATOR = " | "

DEFAULT_MODEL_FILE = "model.onnx"


def pair_label(product: str, issue: str) -> str:
    return f"{product}{PAIR_SEPARATOR}{issue}"


def split_pair(label: str) -> tuple[str, str]:
    product, issue = label.split(PAIR_SEPARATOR, 1)

    return product, issue


@dataclass
class Prediction:
    product: str
    issue: str
    # The probability of the chosen product-issue pair
    confidence: float


class Classifier:
    """Predicts one product-issue pair with a confidence.

    Loading the model takes a few seconds, so create one instance per process
    and reuse it for every complaint.
    """

    def __init__(
        self, session: onnxruntime.InferenceSession, tokenizer: Tokenizer, labels: list[str], version: str
    ):
        self.session = session
        self.tokenizer = tokenizer
        self.labels = labels
        self.version = version

    @classmethod
    def load(cls, model_dir: str | Path, model_file: str = DEFAULT_MODEL_FILE) -> Classifier:
        model_dir = Path(model_dir)
        metadata = json.loads((model_dir / "metadata.json").read_text())

        tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        tokenizer.enable_truncation(max_length=metadata["settings"]["max_length"])
        tokenizer.no_padding()

        session = onnxruntime.InferenceSession(
            str(model_dir / model_file), providers=["CPUExecutionProvider"]
        )

        return cls(session, tokenizer, metadata["labels"], metadata["version"])

    def predict(self, narrative: str) -> Prediction:
        encoding = self.tokenizer.encode(narrative)
        inputs = {
            "input_ids": np.array([encoding.ids], dtype=np.int64),
            "attention_mask": np.array([encoding.attention_mask], dtype=np.int64),
        }

        logits = self.session.run(["logits"], inputs)[0][0]
        # Softmax, shifted by the largest score so the exponentials cannot overflow
        scores = np.exp(logits - logits.max())
        probabilities = scores / scores.sum()

        best = int(probabilities.argmax())
        product, issue = split_pair(self.labels[best])

        return Prediction(product=product, issue=issue, confidence=float(probabilities[best]))
