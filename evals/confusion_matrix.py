"""Draw the product confusion matrix of a saved classifier run.

Usage (from the project root):
    uv run python -m evals.confusion_matrix
    uv run python -m evals.confusion_matrix --result evals/results/classifications/test/classifier-2026-11-21T04-43-50Z.json

Makes no model calls: the product confusion counts are already in the saved run.
Saves a chart in evals/results/confusion_matrix/ in which each row is a true product
and each column the product the classifier chose, shaded by the share of that row's complaints, with the
counts written in. The issue matrix is not drawn: with 51 labels it would be unreadable.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evals.confidence_threshold import SURFACE, TEXT_PRIMARY, TEXT_SECONDARY
from evals.run_evaluation import RESULTS_DIR, TEST_RESULTS_DIR, latest_classifier_result

CONFUSION_MATRIX_DIR = RESULTS_DIR / "confusion_matrix"

# Shorter product names, so the axis labels fit; any other product keeps its full name
SHORT_NAMES = {
    "Checking or savings account": "Checking or savings",
    "Credit reporting or other personal consumer reports": "Credit reporting",
    "Money transfer, virtual currency, or money service": "Money transfer",
    "Payday loan, title loan, personal loan, or advance loan": "Payday or personal loan",
}

# One hue from the chart surface to dark blue, so a darker cell means a larger share of its row
LIGHTEST = SURFACE
DARKEST = "#0c447c"

# Cells shaded darker than this get white counts, so the numbers stay readable
WHITE_TEXT_FROM = 0.55


def short_name(product: str) -> str:
    return SHORT_NAMES.get(product, product)


def row_shares(matrix: list[list[int]]) -> list[list[float]]:
    """Each count as a share of its row, the complaints with that true product; an empty row stays at 0."""

    shares = []
    for row in matrix:
        total = sum(row)
        shares.append([count / total if total else 0.0 for count in row])

    return shares


def top_confusions(confusion: dict[str, Any], count: int = 5) -> list[tuple[int, str, str]]:
    """The most common mistakes as (complaints, true product, chosen product), largest first."""

    labels, matrix = confusion["labels"], confusion["matrix"]
    mistakes = [
        (matrix[i][j], labels[i], labels[j])
        for i in range(len(labels))
        for j in range(len(labels))
        if i != j and matrix[i][j]
    ]

    return sorted(mistakes, key=lambda mistake: mistake[0], reverse=True)[:count]


def plot_confusion(confusion: dict[str, Any], sample_size: int, path: Path) -> None:
    """Save the matrix as a chart, shaded by row share with each cell's count written in."""

    import matplotlib

    matplotlib.use("Agg")  # draws to files, with no window
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    labels = [short_name(label) for label in confusion["labels"]]
    matrix = confusion["matrix"]
    shares = row_shares(matrix)
    colormap = LinearSegmentedColormap.from_list("row-share", [LIGHTEST, DARKEST])

    figure, ax = plt.subplots(figsize=(9, 8), facecolor=SURFACE)
    ax.imshow(shares, cmap=colormap, vmin=0, vmax=1)

    # Empty cells are left blank, so the mistakes that did happen stand out
    for i, row in enumerate(matrix):
        for j, count in enumerate(row):
            if count:
                color = "white" if shares[i][j] >= WHITE_TEXT_FROM else TEXT_PRIMARY
                ax.text(j, i, str(count), ha="center", va="center", color=color, fontsize=9)

    ax.set_xticks(range(len(labels)), labels, rotation=40, ha="right", color=TEXT_SECONDARY, fontsize=9)
    ax.set_yticks(range(len(labels)), labels, color=TEXT_SECONDARY, fontsize=9)
    ax.set_xlabel("Product the classifier chose", color=TEXT_SECONDARY)
    ax.set_ylabel("True product (CFPB label)", color=TEXT_SECONDARY)
    ax.set_title(
        f"Classifier's product answers on {sample_size:,} test complaints, shaded by share of each row",
        color=TEXT_PRIMARY,
        fontsize=10,
        loc="left",
    )
    ax.tick_params(length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)

    figure.tight_layout()
    figure.savefig(path, dpi=150, facecolor=SURFACE)
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--result", type=Path, default=None, help="a saved classifier run; the newest test run by default"
    )
    args = parser.parse_args()

    source = args.result or latest_classifier_result(TEST_RESULTS_DIR)
    saved = json.loads(source.read_text())
    confusion = saved["metrics"]["product_confusion"]

    CONFUSION_MATRIX_DIR.mkdir(parents=True, exist_ok=True)
    path = CONFUSION_MATRIX_DIR / f"{source.stem}-product.png"
    plot_confusion(confusion, saved["sample_size"], path)

    print(f"From {source.name} ({saved['sample_size']:,} complaints)\n")
    print("Most common mistakes:")
    for count, true_product, chosen in top_confusions(confusion):
        print(f"  {count:>3}  {short_name(true_product)} -> {short_name(chosen)}")
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
