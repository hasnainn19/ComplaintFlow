"""Compare the hybrid classifier at many baseline and LLM thresholds, to choose them from data.

Usage (from the project root):
    uv run python -m evals.hybrid_threshold_sweep

Works out the hybrid from the latest saved baseline and LLM runs at every pair of
thresholds, with no API calls, and saves a folder in evals/results/ holding the
numbers (results.json) and one chart per question.

The baseline threshold decides which baseline answers are used without calling the
LLM, so it sets the cost and changes the answers. The LLM threshold only decides
which LLM answers go to a person, so it sets the review rate and the accuracy of
the answers not sent to review.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from evals import metrics
from evals.hybrid import combine
from evals.run import RESULTS_DIR, git_commit, latest_result
from pipeline.classifiers.llm import load_allowed_issues

# The whole range, 0.00 to 1.00. At a baseline threshold of 0.00 every baseline answer
# with a known product-issue pair is used, and only unknown pairs go to the LLM; at
# 1.00 every complaint goes to the LLM.
BASELINE_THRESHOLDS = [round(0.05 * step, 2) for step in range(21)]
# Extra points at 0.97 and 0.99, where the share sent to review changes fastest
LLM_THRESHOLDS = sorted([round(0.05 * step, 2) for step in range(21)] + [0.97, 0.99])

# Baseline thresholds drawn as lines in the LLM threshold chart: the two extremes, and 0.20,
# which the first two charts show gives the best accuracy for its cost
CHART_BASELINE_THRESHOLDS = {
    0.00: "Baseline 0.00 (only unknown pairs go to the LLM)",
    0.20: "Baseline 0.20 (best measured accuracy)",
    1.00: "Baseline 1.00 (every complaint goes to the LLM)",
}

# Light-mode chart colors: three categorical hues in fixed order, then reference, text and surface
SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a"]
REFERENCE = "#8a8984"
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
SURFACE = "#fcfcfb"
LINE = {"linewidth": 2, "marker": "o", "markersize": 4}

CHART_FILES = [
    "accuracy-by-baseline-threshold.png",
    "llm-cost-by-baseline-threshold.png",
    "review-and-accuracy-by-llm-threshold.png",
]


def summarize(
    rows: list[dict[str, Any]], baseline_threshold: float, llm_threshold: float
) -> dict[str, Any]:
    """The numbers for one pair of thresholds, from that hybrid's rows."""

    # Answers from the baseline or the LLM that no review rule flagged, so they go out unchecked
    not_sent_to_review = [row for row in rows if row["status"] == "done"]

    def accuracy(selected: list[dict[str, Any]], field: str) -> float | None:
        if not selected:
            return None

        true = [row[f"true_{field}"] for row in selected]

        return metrics.accuracy(true, [row[field] for row in selected])

    return {
        "baseline_threshold": baseline_threshold,
        "llm_threshold": llm_threshold,
        "baseline_share": sum(row["source"] == "baseline" for row in rows) / len(rows),
        "review_rate": metrics.review_rate([row["status"] for row in rows]),
        "product_accuracy": accuracy(rows, "product"),
        "issue_accuracy": accuracy(rows, "issue"),
        "not_sent_to_review_product_accuracy": accuracy(not_sent_to_review, "product"),
        "not_sent_to_review_issue_accuracy": accuracy(not_sent_to_review, "issue"),
        "cost_per_1000_usd": metrics.cost_per_1000([row["cost_usd"] for row in rows]),
    }


def sweep(
    baseline_rows: list[dict[str, Any]],
    llm_rows: list[dict[str, Any]],
    allowed_issues: dict[str, list[str]],
) -> list[dict[str, Any]]:
    """One summary per pair of thresholds."""

    return [
        summarize(combine(baseline_rows, llm_rows, allowed_issues, baseline, llm), baseline, llm)
        for baseline in BASELINE_THRESHOLDS
        for llm in LLM_THRESHOLDS
    ]


def plot_charts(entries: list[dict[str, Any]], references: dict[str, dict], folder: Path) -> None:
    """Save one chart per question in the folder. `references` holds the baseline-only and LLM-only scores."""

    import matplotlib

    matplotlib.use("Agg")  # draws to files, with no window
    import matplotlib.pyplot as plt

    def by_baseline() -> list[dict[str, Any]]:
        # Answers and cost depend only on the baseline threshold, so any one LLM threshold gives them
        return [entry for entry in entries if entry["llm_threshold"] == LLM_THRESHOLDS[0]]

    def by_llm(baseline: float) -> list[dict[str, Any]]:
        return [entry for entry in entries if entry["baseline_threshold"] == baseline]

    def save(figure, name: str, space_below: float = 0.0) -> None:
        # space_below leaves room under the panels for a shared legend
        figure.tight_layout(rect=(0, space_below, 1, 1))
        figure.savefig(folder / name, dpi=150, facecolor=SURFACE)
        plt.close(figure)

    # Accuracy of every answer, by baseline threshold, with the two pure approaches for comparison
    figure, axes = plt.subplots(1, 2, figsize=(12, 4.5), facecolor=SURFACE)
    figure.suptitle("Accuracy of every answer, by baseline threshold", color=TEXT_PRIMARY, x=0.01, ha="left")
    for ax, field, title in zip(axes, ("product_accuracy", "issue_accuracy"), ("Product", "Issue")):
        line = by_baseline()
        ax.plot(*xy(line, "baseline_threshold", field), color=SERIES_COLORS[0], **LINE)
        for (name, scores), dash in zip(references.items(), ("--", ":")):
            ax.axhline(scores[field], color=REFERENCE, linestyle=dash, linewidth=1.2)
            ax.annotate(name, (1.0, scores[field]), xytext=(-4, 4), textcoords="offset points",
                        ha="right", color=TEXT_SECONDARY, fontsize=8)
        style(ax, title, "Baseline threshold", "Accuracy")
    same_span(axes)
    save(figure, CHART_FILES[0])

    # LLM cost, by baseline threshold
    figure, ax = plt.subplots(figsize=(7, 4.5), facecolor=SURFACE)
    ax.plot(*xy(by_baseline(), "baseline_threshold", "cost_per_1000_usd"), color=SERIES_COLORS[0], **LINE)
    style(ax, "LLM cost per 1,000 complaints, by baseline threshold", "Baseline threshold", "USD")
    ax.set_ylim(bottom=0)
    save(figure, CHART_FILES[1])

    # Review work and what it buys, by LLM threshold: stacked so one threshold reads straight down
    figure, axes = plt.subplots(3, 1, figsize=(9, 11), sharex=True, facecolor=SURFACE)
    figure.suptitle("Review work and accuracy, by LLM threshold", color=TEXT_PRIMARY, x=0.01, ha="left")
    panels = [
        ("review_rate", "Share of complaints sent to review", "Share sent to review"),
        ("not_sent_to_review_issue_accuracy", "Issue accuracy of answers not sent to review", "Accuracy"),
        ("not_sent_to_review_product_accuracy", "Product accuracy of answers not sent to review", "Accuracy"),
    ]
    for ax, (field, title, ylabel) in zip(axes, panels):
        for (baseline, label), color in zip(CHART_BASELINE_THRESHOLDS.items(), SERIES_COLORS):
            ax.plot(*xy(by_llm(baseline), "llm_threshold", field), color=color, label=label, **LINE)
        style(ax, title, "LLM threshold" if ax is axes[-1] else "", ylabel)
    axes[0].set_ylim(0, 1)
    same_span(axes[1:])
    # One legend for all panels, below them, since the lines are the same in each
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(
        handles, labels, loc="lower center", ncol=2, frameon=False, labelcolor=TEXT_SECONDARY, fontsize=8
    )
    save(figure, CHART_FILES[2], space_below=0.05)


def xy(line: list[dict[str, Any]], x_field: str, y_field: str) -> tuple[list[float], list[float]]:
    """The x and y values of a line; a missing value (no answers left) becomes a gap."""

    xs = [entry[x_field] for entry in line]
    ys = [float("nan") if entry[y_field] is None else entry[y_field] for entry in line]

    return xs, ys


def style(ax, title: str, xlabel: str, ylabel: str) -> None:
    """Quiet axes and grid, so the lines carry the chart. Thresholds and shares run exactly 0 to 1."""

    ax.set_facecolor(SURFACE)
    ax.set_title(title, color=TEXT_PRIMARY, fontsize=10, loc="left")
    ax.set_xlabel(xlabel, color=TEXT_SECONDARY)
    ax.set_ylabel(ylabel, color=TEXT_SECONDARY)
    ax.set_xlim(0, 1)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    ax.grid(color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)


def same_span(axes) -> None:
    """Give accuracy panels the same vertical span, so an equal change looks equal in each.

    Each panel keeps its own range of values, but both cover as many accuracy points
    as the panel whose values spread the widest.
    """

    limits = [ax.get_ylim() for ax in axes]
    span = max(top - bottom for bottom, top in limits)

    for ax, (bottom, top) in zip(axes, limits):
        middle = (bottom + top) / 2
        # Accuracy cannot go above 1, so a panel near the top is moved down rather than past it
        upper = min(middle + span / 2, 1.0)
        ax.set_ylim(upper - span, upper)


def legend(ax, location: str) -> None:
    ax.legend(frameon=False, labelcolor=TEXT_SECONDARY, fontsize=8, loc=location)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline-run", default="baseline", help="config name of the baseline run to use")
    parser.add_argument("--llm-run", default="llm", help="config name of the LLM run to use")
    parser.add_argument("--baseline-model-dir", default="models/baseline/v1")
    args = parser.parse_args()

    sources = {}
    saved = {}
    for role, name in (("baseline", args.baseline_run), ("llm", args.llm_run)):
        path = latest_result(name)
        saved[role] = json.loads(path.read_text())
        sources[role] = {"file": path.name, "git": saved[role]["git"]}

    allowed_issues = load_allowed_issues(args.baseline_model_dir)
    entries = sweep(saved["baseline"]["rows"], saved["llm"]["rows"], allowed_issues)
    references = {
        "Baseline only classification": saved["baseline"]["metrics"],
        "LLM only classification": saved["llm"]["metrics"],
    }

    created_at = datetime.now(timezone.utc)
    folder = RESULTS_DIR / f"hybrid-threshold-sweep-{created_at.strftime('%Y-%m-%dT%H-%M-%SZ')}"
    folder.mkdir(parents=True)

    result = {
        "created_at": created_at.isoformat(timespec="seconds"),
        "git": git_commit(),
        "sources": sources,
        "baseline_thresholds": BASELINE_THRESHOLDS,
        "llm_thresholds": LLM_THRESHOLDS,
        "results": entries,
    }
    (folder / "results.json").write_text(json.dumps(result, indent=2))
    plot_charts(entries, references, folder)

    print(f"Compared {len(entries)} threshold pairs")
    print(f"From {sources['baseline']['file']} and {sources['llm']['file']}")
    print(f"Saved {folder}")


if __name__ == "__main__":
    main()
