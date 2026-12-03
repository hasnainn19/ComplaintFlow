"""Train the complaint classifier by fine-tuning a pretrained transformer.

Usage (from the project root, with a GPU):
    uv run --group training python -m scripts.train_classifier --limit 5000 --epochs 1
    uv run --group training python -m scripts.train_classifier

Starts from a pretrained encoder downloaded from Hugging Face and trains it on
data/processed/training/train.parquet to choose one product-issue pair, so it
only ever gives pairs seen in training. Measures it on
data/processed/validation/val.parquet and saves the model, its tokenizer,
metadata.json and val_metrics.json to models/classifier/v1/.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import transformers
from sklearn.metrics import accuracy_score, f1_score
from torch.optim.lr_scheduler import LambdaLR
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from pipeline.labels import pair_label, split_pair

PROCESSED_DIR = Path("data/processed")
MODEL_DIR = Path("models/classifier/v1")
VERSION = "classifier-v1"

PROGRESS_EVERY = 50


@dataclass
class TrainingSettings:
    """Training settings; changes are recorded in docs/decisions.md."""

    model_name: str = "answerdotai/ModernBERT-base"
    max_length: int = 512
    batch_size: int = 16
    epochs: int = 2
    learning_rate: float = 3e-5
    weight_decay: float = 0.01
    # Share of steps over which the learning rate climbs from zero, which keeps the first updates gentle
    warmup_share: float = 0.06
    seed: int = 42


def length_sorted_batches(
    lengths: list[int], batch_size: int, shuffle: bool, seed: int = 0
) -> list[list[int]]:
    """Batches of positions in which texts have similar lengths, so little padding is needed.

    When shuffling, texts are grouped into chunks of 50 batches at random and only
    sorted within each chunk, so batches still vary from one epoch to the next.
    """

    positions = list(range(len(lengths)))
    chunk = batch_size * 50

    if shuffle:
        random.Random(seed).shuffle(positions)
    else:
        chunk = len(positions)

    batches = []
    for start in range(0, len(positions), chunk):
        group = sorted(positions[start : start + chunk], key=lambda position: lengths[position])
        batches.extend(group[i : i + batch_size] for i in range(0, len(group), batch_size))

    if shuffle:
        random.Random(seed + 1).shuffle(batches)

    return batches


def collate(encodings: list[list[int]], positions: list[int], pad_id: int, device: torch.device) -> dict:
    """Pad one batch of token lists to the longest of them."""

    longest = max(len(encodings[position]) for position in positions)
    input_ids = torch.full((len(positions), longest), pad_id, dtype=torch.long)
    attention_mask = torch.zeros((len(positions), longest), dtype=torch.long)

    for row, position in enumerate(positions):
        tokens = encodings[position]
        input_ids[row, : len(tokens)] = torch.tensor(tokens)
        attention_mask[row, : len(tokens)] = 1

    return {"input_ids": input_ids.to(device), "attention_mask": attention_mask.to(device)}


def precision(device: torch.device) -> tuple[torch.dtype | None, bool]:
    """The reduced precision to train in, and whether losses need scaling.

    bfloat16 where the GPU supports it (RTX 30 series and newer); otherwise float16,
    whose small range needs the loss scaled up to keep gradients from rounding to zero.
    """

    if device.type != "cuda":
        return None, False
    if torch.cuda.is_bf16_supported():
        return torch.bfloat16, False

    return torch.float16, True


def predict(
    model, encodings: list[list[int]], pad_id: int, batch_size: int, device: torch.device
) -> np.ndarray:
    """Probabilities for every label, one row per text, in the order given."""

    model.eval()
    dtype, _ = precision(device)
    lengths = [len(tokens) for tokens in encodings]
    probabilities = np.zeros((len(encodings), model.config.num_labels), dtype=np.float32)

    with torch.no_grad():
        for positions in length_sorted_batches(lengths, batch_size * 2, shuffle=False):
            batch = collate(encodings, positions, pad_id, device)
            with torch.autocast(device.type, dtype=dtype, enabled=dtype is not None):
                logits = model(**batch).logits
            probabilities[positions] = torch.softmax(logits.float(), dim=-1).cpu().numpy()

    return probabilities


def evaluate(probabilities: np.ndarray, labels: list[str], val: pd.DataFrame) -> dict:
    """Product, issue and pair accuracy, and issue macro-F1, of the top predictions."""

    predicted = [split_pair(labels[index]) for index in probabilities.argmax(axis=1)]
    products = [product for product, _ in predicted]
    issues = [issue for _, issue in predicted]
    pair_correct = (val["product"].to_numpy() == np.array(products)) & (
        val["issue"].to_numpy() == np.array(issues)
    )

    return {
        "rows": len(val),
        "product_accuracy": accuracy_score(val["product"], products),
        "issue_accuracy": accuracy_score(val["issue"], issues),
        "pair_accuracy": float(pair_correct.mean()),
        "issue_macro_f1": f1_score(
            val["issue"], issues, labels=sorted(val["issue"].unique()), average="macro", zero_division=0
        ),
        "mean_confidence": float(probabilities.max(axis=1).mean()),
    }


def learning_rate_factor(step: int, warmup_steps: int, total_steps: int) -> float:
    """Climbs linearly to the full learning rate during warmup, then falls linearly to zero."""

    if step < warmup_steps:
        return step / warmup_steps

    return max(0.0, (total_steps - step) / max(1, total_steps - warmup_steps))


def train(
    train_df: pd.DataFrame, val_df: pd.DataFrame, settings: TrainingSettings, model_dir: Path
) -> dict:
    torch.manual_seed(settings.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type == "cpu":
        print("No GPU found: training on the CPU will be very slow.")

    train_pairs = [pair_label(p, i) for p, i in zip(train_df["product"], train_df["issue"])]
    labels = sorted(set(train_pairs))
    label_ids = {label: index for index, label in enumerate(labels)}
    targets = torch.tensor([label_ids[pair] for pair in train_pairs])

    tokenizer = AutoTokenizer.from_pretrained(settings.model_name)
    model = AutoModelForSequenceClassification.from_pretrained(
        settings.model_name,
        num_labels=len(labels),
        id2label=dict(enumerate(labels)),
        label2id=label_ids,
    ).to(device)

    # Tokenized once up front; each text is cut to max_length tokens
    def encode(texts: pd.Series) -> list[list[int]]:
        return tokenizer(list(texts), truncation=True, max_length=settings.max_length)["input_ids"]

    print("Tokenizing...")
    train_encodings = encode(train_df["narrative"])
    val_encodings = encode(val_df["narrative"])
    train_lengths = [len(tokens) for tokens in train_encodings]

    steps_per_epoch = math.ceil(len(train_encodings) / settings.batch_size)
    total_steps = steps_per_epoch * settings.epochs
    warmup_steps = max(1, int(total_steps * settings.warmup_share))

    optimizer = torch.optim.AdamW(
        model.parameters(), lr=settings.learning_rate, weight_decay=settings.weight_decay
    )
    scheduler = LambdaLR(optimizer, lambda step: learning_rate_factor(step, warmup_steps, total_steps))
    dtype, scale_loss = precision(device)
    scaler = torch.amp.GradScaler(enabled=scale_loss)

    print(
        f"Training {settings.model_name} on {len(labels)} product-issue pairs, "
        f"{total_steps:,} steps on {device}"
    )
    started = time.perf_counter()
    step = 0

    for epoch in range(1, settings.epochs + 1):
        model.train()
        running_loss, running_steps = 0.0, 0

        batches = length_sorted_batches(
            train_lengths, settings.batch_size, shuffle=True, seed=settings.seed + epoch
        )
        for positions in batches:
            batch = collate(train_encodings, positions, tokenizer.pad_token_id, device)

            with torch.autocast(device.type, dtype=dtype, enabled=dtype is not None):
                loss = model(**batch, labels=targets[positions].to(device)).loss

            optimizer.zero_grad()
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()

            step += 1
            running_loss += loss.item()
            running_steps += 1

            if step % PROGRESS_EVERY == 0 or step == total_steps:
                elapsed = time.perf_counter() - started
                remaining = elapsed / step * (total_steps - step)
                print(
                    f"  epoch {epoch} step {step:,}/{total_steps:,}  "
                    f"loss {running_loss / running_steps:.3f}  "
                    f"{elapsed / 60:.1f} min so far, about {remaining / 60:.0f} min left"
                )
                running_loss, running_steps = 0.0, 0

        pad_id = tokenizer.pad_token_id
        probabilities = predict(model, val_encodings, pad_id, settings.batch_size, device)
        epoch_metrics = evaluate(probabilities, labels, val_df)
        print(
            f"Epoch {epoch} validation: product {epoch_metrics['product_accuracy']:.3f}, "
            f"issue {epoch_metrics['issue_accuracy']:.3f}, "
            f"issue macro-F1 {epoch_metrics['issue_macro_f1']:.3f}"
        )

    model_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(model_dir)
    tokenizer.save_pretrained(model_dir)

    metrics = {"version": VERSION, "split": "validation", **epoch_metrics}
    metadata = {
        "version": VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "train_rows": len(train_df),
        "val_rows": len(val_df),
        "labels": labels,
        "settings": asdict(settings),
        "training_minutes": round((time.perf_counter() - started) / 60, 1),
        "torch_version": torch.__version__,
        "transformers_version": transformers.__version__,
    }
    for name, content in [("metadata.json", metadata), ("val_metrics.json", metrics)]:
        (model_dir / name).write_text(json.dumps(content, indent=2) + "\n")

    return metrics


def main() -> None:
    defaults = TrainingSettings()

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    parser.add_argument("--model-name", default=defaults.model_name)
    parser.add_argument("--epochs", type=int, default=defaults.epochs)
    parser.add_argument("--batch-size", type=int, default=defaults.batch_size)
    parser.add_argument("--learning-rate", type=float, default=defaults.learning_rate)
    parser.add_argument("--max-length", type=int, default=defaults.max_length)
    parser.add_argument(
        "--limit", type=int, default=None, help="train on only this many complaints, for a quick test"
    )
    args = parser.parse_args()

    settings = TrainingSettings(
        model_name=args.model_name,
        max_length=args.max_length,
        batch_size=args.batch_size,
        epochs=args.epochs,
        learning_rate=args.learning_rate,
    )

    columns = ["narrative", "product", "issue"]
    train_df = pd.read_parquet(args.processed_dir / "training" / "train.parquet", columns=columns)
    val_df = pd.read_parquet(args.processed_dir / "validation" / "val.parquet", columns=columns)

    if args.limit:
        # A quick test also validates on fewer complaints, in proportion
        train_df = train_df.sample(n=args.limit, random_state=settings.seed)
        val_df = val_df.sample(n=max(500, args.limit // 5), random_state=settings.seed)

    print(f"Training on {len(train_df):,} complaints, validating on {len(val_df):,}")
    metrics = train(train_df, val_df, settings, args.model_dir)

    print(
        f"\nValidation: product accuracy {metrics['product_accuracy']:.3f}, "
        f"issue accuracy {metrics['issue_accuracy']:.3f}, issue macro-F1 {metrics['issue_macro_f1']:.3f}"
    )
    print(f"Saved the model, tokenizer, metadata.json and val_metrics.json to {args.model_dir}")


if __name__ == "__main__":
    main()
