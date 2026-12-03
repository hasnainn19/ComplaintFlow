"""Convert the trained classifier to ONNX, so it can run without PyTorch.

Usage (from the project root):
    uv run --group training python -m scripts.export_classifier

Reads the model saved by scripts/train_classifier.py, writes model.onnx beside
it, and checks that both give the same probabilities on a few validation complaints.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import onnxruntime
import pandas as pd
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

MODEL_DIR = Path("models/classifier/v1")
CHECK_FILE = Path("data/processed/validation/val.parquet")
CHECK_COUNT = 20


class LogitsOnly(torch.nn.Module):
    """Wraps the model so the exported graph takes two arrays and returns only the label scores."""

    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, input_ids, attention_mask):
        return self.model(input_ids=input_ids, attention_mask=attention_mask).logits


def export(model_dir: Path, onnx_path: Path) -> None:
    model = AutoModelForSequenceClassification.from_pretrained(model_dir).eval()
    tokenizer = AutoTokenizer.from_pretrained(model_dir)
    example = tokenizer(["An example complaint about a late fee on my card."] * 2, return_tensors="pt")

    # Batch size and text length vary from call to call, so both are left open in the graph
    batch = torch.export.Dim("batch")
    length = torch.export.Dim("length", min=2, max=8192)
    dynamic = {0: batch, 1: length}

    torch.onnx.export(
        LogitsOnly(model).eval(),
        (example["input_ids"], example["attention_mask"]),
        onnx_path,
        input_names=["input_ids", "attention_mask"],
        output_names=["logits"],
        dynamic_shapes={"input_ids": dynamic, "attention_mask": dynamic},
        dynamo=True,
        # One file rather than a graph plus a separate weights file; fine below 2 GB
        external_data=False,
    )


def largest_difference(model_dir: Path, onnx_path: Path, texts: list[str]) -> float:
    """The largest gap between PyTorch's and ONNX's label probabilities over the texts."""

    model = AutoModelForSequenceClassification.from_pretrained(model_dir).eval()
    tokenizer = AutoTokenizer.from_pretrained(model_dir)
    session = onnxruntime.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])

    largest = 0.0
    for text in texts:
        inputs = tokenizer(text, truncation=True, max_length=512, return_tensors="pt")

        with torch.no_grad():
            expected = torch.softmax(model(**inputs).logits, dim=-1).numpy()

        logits = session.run(None, {name: tensor.numpy() for name, tensor in inputs.items()})[0]
        actual = np.exp(logits) / np.exp(logits).sum(axis=-1, keepdims=True)
        largest = max(largest, float(np.abs(expected - actual).max()))

    return largest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    args = parser.parse_args()

    onnx_path = args.model_dir / "model.onnx"

    print("Exporting to ONNX...")
    export(args.model_dir, onnx_path)

    texts = pd.read_parquet(CHECK_FILE, columns=["narrative"])["narrative"].head(CHECK_COUNT).tolist()
    size_mb = onnx_path.stat().st_size / 1_000_000
    gap = largest_difference(args.model_dir, onnx_path, texts)
    print(f"{onnx_path.name}: {size_mb:,.0f} MB, largest probability gap from PyTorch {gap:.4f}")


if __name__ == "__main__":
    main()
