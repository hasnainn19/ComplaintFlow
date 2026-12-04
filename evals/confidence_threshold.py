"""Compare confidence thresholds on a saved classifier run, to choose one from data.

Usage (from the project root):
    uv run python -m evals.confidence_threshold
    uv run python -m evals.confidence_threshold --result evals/results/classifications/validation/classifier-2026-12-04T01-39-13Z.json

For each threshold, answers below it count as sent to review. Works out the share
sent to review, how accurate the kept answers are, and how accurate the ones sent to
review were: what each share of review buys, and whether review catches answers that
really were wrong. Makes no model calls: the confidence of every answer is already in
the saved run. Prints a table and saves a folder in evals/results/threshold_tuning/
holding the numbers (results.json) and a chart of accuracy against the share sent
to review.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evals import metrics
from evals.run_evaluation import RESULTS_DIR, VALIDATION_RESULTS_DIR, git_commit, latest_classifier_result
from pipeline.config import Settings

# 0.00 sends nothing to review; above 0.95 almost every answer would go
THRESHOLDS = [round(0.05 * step, 2) for step in range(20)]

# The chart shows every other threshold, so its points and labels stay readable
CHART_THRESHOLDS = [round(0.1 * step, 1) for step in range(10)]

# The point whose label the chart's arrow explains
ARROW_THRESHOLD = 0.5

CURRENT_THRESHOLD = Settings.model_fields["confidence_threshold"].default

# Light-mode chart colors: categorical hues in fixed order, then text, grid and surface
SERIES_COLORS = ["#2a78d6", "#eb6834"]
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
SURFACE = "#fcfcfb"
LINE = {"linewidth": 2, "marker": "o", "markersize": 4}

CHART_FILE = "accuracy-against-review-rate.png"

THRESHOLD_TUNING_DIR = RESULTS_DIR / "threshold_tuning"

# Thresholds below this send almost nothing to review, so their points sit too close together to label
FIRST_LABELLED = 0.3


def scores_at(rows: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    """What sending every answer below this confidence to review would give.

    Scores of a part with no answers in it are None.
    """

    kept = [row for row in rows if row["confidence"] >= threshold]
    reviewed = [row for row in rows if row["confidence"] < threshold]

    def accuracy(part: list[dict[str, Any]], field: str) -> float | None:
        if not part:
            return None

        return metrics.accuracy([row[f"true_{field}"] for row in part], [row[field] for row in part])

    kept_macro_f1 = (
        metrics.macro_f1([row["true_issue"] for row in kept], [row["issue"] for row in kept]) if kept else None
    )

    return {
        "threshold": threshold,
        "review_rate": len(reviewed) / len(rows),
        "kept_product_accuracy": accuracy(kept, "product"),
        "kept_issue_accuracy": accuracy(kept, "issue"),
        "kept_issue_macro_f1": kept_macro_f1,
        # Low values here mean review is catching answers that really were wrong
        "reviewed_issue_accuracy": accuracy(reviewed, "issue"),
    }


def sweep(rows: list[dict[str, Any]], thresholds: list[float]) -> list[dict[str, Any]]:
    return [scores_at(rows, threshold) for threshold in sorted(thresholds)]


def format_table(table: list[dict[str, Any]]) -> str:
    def number(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.3f}"

    lines = ["threshold  review  kept product  kept issue  kept issue F1  reviewed issue"]
    for row in table:
        lines.append(
            f"{row['threshold']:>9.2f}  {row['review_rate']:>6.1%}  {number(row['kept_product_accuracy']):>12}  "
            f"{number(row['kept_issue_accuracy']):>10}  {number(row['kept_issue_macro_f1']):>13}  "
            f"{number(row['reviewed_issue_accuracy']):>14}"
        )

    return "\n".join(lines)


def plot_chart(table: list[dict[str, Any]], folder: Path) -> None:
    """Save the accuracy of the kept answers against the share sent to review, with each point's threshold."""

    import matplotlib

    matplotlib.use("Agg")  # draws to files, with no window
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    table = [row for row in table if any(abs(row["threshold"] - shown) < 1e-9 for shown in CHART_THRESHOLDS)]

    figure, ax = plt.subplots(figsize=(9, 5.5), facecolor=SURFACE)
    rates = [row["review_rate"] for row in table]

    for field, label, color in (
        ("kept_product_accuracy", "Product", SERIES_COLORS[0]),
        ("kept_issue_accuracy", "Issue", SERIES_COLORS[1]),
    ):
        accuracies = [float("nan") if row[field] is None else row[field] for row in table]
        ax.plot(rates, accuracies, color=color, label=label, **LINE)

    label_thresholds(ax, table, "kept_product_accuracy", above=True)
    label_thresholds(ax, table, "kept_issue_accuracy", above=False)
    explain_labels(ax, table)
    style(
        ax,
        "Accuracy of the answers kept, against the share sent to review",
        "Share of complaints sent to review",
        "Accuracy",
    )
    ax.xaxis.set_major_formatter(PercentFormatter(1.0))
    ax.set_xlim(left=0)
    ax.legend(
        frameon=False, labelcolor=TEXT_SECONDARY, fontsize=11, markerscale=1.5, handlelength=3, loc="lower right"
    )

    figure.tight_layout()
    figure.savefig(folder / CHART_FILE, dpi=150, facecolor=SURFACE)
    plt.close(figure)


def label_thresholds(ax, table: list[dict[str, Any]], field: str, above: bool) -> None:
    """Label the points on one line with their threshold, from FIRST_LABELLED up, above or below the line."""

    for row in table:
        if row[field] is None or row["threshold"] < FIRST_LABELLED - 1e-9:
            continue

        ax.annotate(
            f"{row['threshold']:.2f}",
            (row["review_rate"], row[field]),
            xytext=(-12, 8) if above else (6, -12),
            textcoords="offset points",
            color=TEXT_SECONDARY,
            fontsize=9,
        )


def explain_labels(ax, table: list[dict[str, Any]]) -> None:
    """Explain the labels: one note between the lines, with an arrow to the same threshold on each line."""

    point = next((row for row in table if abs(row["threshold"] - ARROW_THRESHOLD) < 1e-9), None)
    if point is None or point["kept_issue_accuracy"] is None:
        return

    # Just right of the two points, halfway between the lines
    note_at = (point["review_rate"] + 0.08, (point["kept_product_accuracy"] + point["kept_issue_accuracy"]) / 2)
    arrow = {"arrowstyle": "->", "color": TEXT_SECONDARY, "linewidth": 1, "shrinkB": 5}

    # The second note is invisible: it only gives its arrow the same starting edge as the first
    for field, text_color in (("kept_product_accuracy", TEXT_SECONDARY), ("kept_issue_accuracy", (0, 0, 0, 0))):
        ax.annotate(
            # Mathtext draws the two words in bold within the plain sentence
            "At what confidence should we send\nanswers for review? (" + r"$\bf{confidence\ threshold}$" + ")",
            xy=(point["review_rate"], point[field]),
            xytext=note_at,
            textcoords="data",
            ha="center",
            va="center",
            color=text_color,
            fontsize=9,
            arrowprops=arrow,
        )


def style(ax, title: str, xlabel: str, ylabel: str) -> None:
    """Quiet axes and grid, so the lines carry the chart."""

    ax.set_facecolor(SURFACE)
    ax.set_title(title, color=TEXT_PRIMARY, fontsize=10, loc="left")
    ax.set_xlabel(xlabel, color=TEXT_SECONDARY)
    ax.set_ylabel(ylabel, color=TEXT_SECONDARY)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--result", type=Path, default=None, help="a saved classifier run; the newest validation run by default"
    )
    args = parser.parse_args()

    # The threshold is chosen on validation data, so the test set stays untouched for the final scores
    source = args.result or latest_classifier_result(VALIDATION_RESULTS_DIR)
    saved = json.loads(source.read_text())
    table = sweep(saved["rows"], THRESHOLDS)

    created_at = datetime.now(timezone.utc)
    folder = THRESHOLD_TUNING_DIR / f"confidence-threshold-{created_at.strftime('%Y-%m-%dT%H-%M-%SZ')}"
    folder.mkdir(parents=True)

    result = {
        "created_at": created_at.isoformat(timespec="seconds"),
        "git": git_commit(),
        "source": {"file": source.name, "git": saved["git"]},
        "current_threshold": CURRENT_THRESHOLD,
        "results": table,
    }
    (folder / "results.json").write_text(json.dumps(result, indent=2))
    plot_chart(table, folder)

    print(f"From {source.name} ({len(saved['rows']):,} complaints)\n")
    print(format_table(table))
    print(f"\nSaved {folder}")


if __name__ == "__main__":
    main()
