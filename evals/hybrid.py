"""The hybrid approach, worked out from saved baseline and LLM runs.

For each complaint the baseline's answer is kept when it is confident; otherwise the
LLM's answer is used, with the same review rules as the live pipeline.
"""

from __future__ import annotations

from typing import Any

from pipeline.routing import baseline_is_confident, review_reason_for
from pipeline.schemas import BaselineGuess, LLMOutput


def combine(
    baseline_rows: list[dict[str, Any]],
    llm_rows: list[dict[str, Any]],
    allowed_issues: dict[str, list[str]],
    baseline_threshold: float,
    llm_confidence_threshold: float,
) -> list[dict[str, Any]]:
    """One hybrid row per complaint. Both runs must cover exactly the same complaints."""

    baseline_by_id = {row["complaint_id"]: row for row in baseline_rows}
    llm_by_id = {row["complaint_id"]: row for row in llm_rows}

    if baseline_by_id.keys() != llm_by_id.keys():
        missing = len(baseline_by_id.keys() ^ llm_by_id.keys())
        raise ValueError(
            f"The baseline and LLM runs do not cover the same complaints ({missing:,} differ)"
        )

    return [
        hybrid_row(
            baseline_by_id[complaint_id],
            llm_by_id[complaint_id],
            allowed_issues,
            baseline_threshold,
            llm_confidence_threshold,
        )
        for complaint_id in sorted(baseline_by_id)
    ]


def hybrid_row(
    baseline: dict[str, Any],
    llm: dict[str, Any],
    allowed_issues: dict[str, list[str]],
    baseline_threshold: float,
    llm_confidence_threshold: float,
) -> dict[str, Any]:
    """What the pipeline would have decided for this complaint, from its two saved answers."""

    guess = BaselineGuess(
        product=baseline["product"],
        product_confidence=baseline["product_confidence"],
        issue=baseline["issue"],
        issue_confidence=baseline["issue_confidence"],
        model_version="saved",
    )
    known_pair = guess.issue in allowed_issues.get(guess.product, [])

    row = {
        "complaint_id": baseline["complaint_id"],
        "true_product": baseline["true_product"],
        "true_issue": baseline["true_issue"],
        "baseline_confidence": min(guess.product_confidence, guess.issue_confidence),
        "llm_confidence": None,
    }

    if baseline_is_confident(guess, known_pair, baseline_threshold):
        return row | {
            "source": "baseline",
            "product": guess.product,
            "issue": guess.issue,
            "status": "done",
            "review_reason": None,
            "cost_usd": 0.0,
            "latency_ms": baseline["latency_ms"],
        }

    # From here the complaint went to the LLM, so its cost and time are added
    sent_to_llm = {
        "cost_usd": llm["cost_usd"],
        "latency_ms": baseline["latency_ms"] + llm["latency_ms"],
        "llm_confidence": llm["llm_confidence"],
    }

    # No valid LLM answer: the pipeline keeps the baseline's answer and sends it to review
    if llm["product"] is None:
        return row | sent_to_llm | {
            "source": "baseline_fallback",
            "product": guess.product,
            "issue": guess.issue,
            "status": "needs_review",
            "review_reason": "invalid_output",
        }

    answer = LLMOutput(
        product=llm["product"],
        issue=llm["issue"],
        urgency=llm["urgency"],
        urgency_reason=llm["urgency_reason"],
        summary=llm["summary"],
        confidence=llm["llm_confidence"],
    )
    reason = review_reason_for(answer, guess, llm_confidence_threshold)

    return row | sent_to_llm | {
        "source": "llm",
        "product": answer.product,
        "issue": answer.issue,
        "status": "needs_review" if reason else "done",
        "review_reason": reason,
    }
