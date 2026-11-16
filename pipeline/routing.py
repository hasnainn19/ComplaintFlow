"""Decides whether the baseline's guess is good enough to keep, or the complaint needs the LLM."""

from __future__ import annotations

from pipeline.schemas import BaselineGuess, ComplaintMessage, NeedsLLMMessage, ResultRecord
from pipeline.urgency import keyword_urgency


def baseline_is_confident(guess: BaselineGuess, known_pair: bool, threshold: float) -> bool:
    """Trust the baseline only if both predictions clear the threshold and the pair was seen in training."""

    return (
        known_pair
        and guess.product_confidence >= threshold
        and guess.issue_confidence >= threshold
    )


def route(
    complaint: ComplaintMessage, guess: BaselineGuess, known_pair: bool, threshold: float
) -> ResultRecord | NeedsLLMMessage:
    """Return the finished result to save, or the message to send on for the LLM."""

    if not baseline_is_confident(guess, known_pair, threshold):
        return NeedsLLMMessage(**complaint.model_dump(), baseline=guess)

    urgency, term = keyword_urgency(complaint.narrative)
    reason = f'Keyword rule: mentions "{term}"' if term else "Keyword rule: no urgent terms"

    return ResultRecord(
        complaint_id=complaint.complaint_id,
        product=guess.product,
        issue=guess.issue,
        urgency=urgency,
        urgency_reason=reason,
        decided_by="baseline",
        status="done",
        baseline_product=guess.product,
        baseline_product_conf=guess.product_confidence,
        baseline_issue=guess.issue,
        baseline_issue_conf=guess.issue_confidence,
        baseline_version=guess.model_version,
    )
