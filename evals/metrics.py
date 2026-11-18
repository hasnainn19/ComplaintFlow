"""Scores for one evaluation run, computed from its per-complaint results."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from sklearn.metrics import confusion_matrix, f1_score


def accuracy(true: Sequence[str], predicted: Sequence[str]) -> float:
    """Share of complaints where the prediction matches the true label."""

    if not true:
        return 0.0

    return sum(t == p for t, p in zip(true, predicted)) / len(true)


def macro_f1(true: Sequence[str], predicted: Sequence[str]) -> float:
    """F1 per label, averaged so that rare labels count as much as common ones.

    Averaged over the labels that occur in `true`: a predicted label that never
    occurs is not a class of its own, but each such prediction still counts as a
    miss for the true label of that complaint.
    """

    if not true:
        return 0.0

    score = f1_score(true, predicted, labels=sorted(set(true)), average="macro", zero_division=0)

    return float(score)


def confusion(true: Sequence[str], predicted: Sequence[str]) -> dict:
    """Counts of each true label against each predicted label, in a form that saves to JSON.

    matrix[i][j] is how many complaints with true label labels[i] were predicted as labels[j].
    """

    labels = sorted(set(true) | set(predicted))
    matrix = confusion_matrix(true, predicted, labels=labels) if labels else np.zeros((0, 0))

    return {"labels": labels, "matrix": matrix.tolist()}


def cost_per_1000(costs: Sequence[float]) -> float:
    """Average cost of one complaint, in USD, scaled to 1,000 complaints."""

    if not costs:
        return 0.0

    return sum(costs) / len(costs) * 1000


def latency_percentiles(latencies_ms: Sequence[float]) -> dict:
    """Median and 95th-percentile latency in milliseconds."""

    if not latencies_ms:
        return {"median_ms": None, "p95_ms": None}

    median, p95 = np.percentile(latencies_ms, [50, 95])

    return {"median_ms": float(median), "p95_ms": float(p95)}


def review_rate(statuses: Sequence[str]) -> float:
    """Share of complaints sent to a person for review."""

    if not statuses:
        return 0.0

    return sum(status == "needs_review" for status in statuses) / len(statuses)
