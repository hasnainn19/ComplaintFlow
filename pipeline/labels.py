"""The product-issue pairs the classifier chooses from, and how each is written as one label."""

from __future__ import annotations

import json
from pathlib import Path

# Joins a product and an issue into one label; neither contains it
PAIR_SEPARATOR = " | "


def pair_label(product: str, issue: str) -> str:
    return f"{product}{PAIR_SEPARATOR}{issue}"


def split_pair(label: str) -> tuple[str, str]:
    product, issue = label.split(PAIR_SEPARATOR, 1)

    return product, issue


def load_pairs(model_dir: str | Path) -> list[tuple[str, str]]:
    """Every (product, issue) pair the classifier in model_dir can give, from its metadata.json."""

    metadata = json.loads((Path(model_dir) / "metadata.json").read_text())

    return [split_pair(label) for label in metadata["labels"]]
