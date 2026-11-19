"""Decides what happens to a complaint after each classifier: keep the answer, try the LLM, or ask a person."""

from __future__ import annotations

import math
from typing import Any, Literal

from pipeline.classifiers.llm import LLMAnswer
from pipeline.schemas import (
    BaselineGuess,
    ComplaintMessage,
    LLMOutput,
    NeedsLLMMessage,
    ResultRecord,
    ReviewMessage,
    ReviewReason,
)
from pipeline.urgency import keyword_urgency

# The baseline counts as fairly sure of its product from this confidence; the LLM
# choosing a different product then is a disagreement worth a person's look
DISAGREEMENT_CONFIDENCE = 0.60


def baseline_confidence(guess: BaselineGuess) -> float:
    """One confidence for the baseline's whole answer: the geometric mean of its product and issue confidence.

    Both parts count, so a shaky product lowers it as much as a shaky issue, and a
    very sure part can make up for a less sure one. It equals the two confidences
    when they are the same, so it reads like a confidence.
    """

    return math.sqrt(guess.product_confidence * guess.issue_confidence)


def baseline_is_confident(guess: BaselineGuess, known_pair: bool, threshold: float) -> bool:
    """Trust the baseline only if its confidence clears the threshold and the pair was seen in training.

    The baseline only chooses pairs seen in training, so known_pair is a safety check that should not fail.
    """

    return known_pair and baseline_confidence(guess) >= threshold


def route(
    complaint: ComplaintMessage, guess: BaselineGuess, known_pair: bool, threshold: float
) -> ResultRecord | NeedsLLMMessage:
    """Return the finished result to save, or the message to send on for the LLM."""

    if not baseline_is_confident(guess, known_pair, threshold):
        return NeedsLLMMessage(**complaint.model_dump(), baseline=guess)

    return ResultRecord(
        complaint_id=complaint.complaint_id,
        product=guess.product,
        issue=guess.issue,
        **keyword_urgency_fields(complaint.narrative),
        decided_by="baseline",
        status="done",
        **baseline_fields(guess),
    )


def review_reason_for(answer: LLMOutput, guess: BaselineGuess, threshold: float) -> ReviewReason | None:
    """Why a valid LLM answer needs a person, or None if it can be kept."""

    if answer.confidence < threshold:
        return "low_llm_confidence"

    if guess.product_confidence >= DISAGREEMENT_CONFIDENCE and guess.product != answer.product:
        return "disagreement"

    return None


def llm_result(message: NeedsLLMMessage, answer: LLMAnswer, threshold: float) -> ResultRecord:
    """The result for a valid LLM answer, marked for review when the answer is unsure or disputed."""

    classification = answer.classification
    reason = review_reason_for(classification, message.baseline, threshold)

    return ResultRecord(
        complaint_id=message.complaint_id,
        product=classification.product,
        issue=classification.issue,
        urgency=classification.urgency,
        urgency_reason=classification.urgency_reason,
        summary=classification.summary,
        decided_by="llm",
        status="needs_review" if reason else "done",
        review_reason=reason,
        **baseline_fields(message.baseline),
        **llm_fields(answer),
        llm_confidence=classification.confidence,
    )


def fallback_to_baseline(
    message: NeedsLLMMessage,
    reason: Literal["invalid_output", "llm_unavailable"],
    answer: LLMAnswer | None = None,
) -> ResultRecord:
    """The baseline's answer, sent to review because the LLM gave no usable answer.

    When the LLM was called but never answered validly, its tokens and cost are kept.
    """

    return ResultRecord(
        complaint_id=message.complaint_id,
        product=message.baseline.product,
        issue=message.baseline.issue,
        **keyword_urgency_fields(message.narrative),
        decided_by="baseline_fallback",
        status="needs_review",
        review_reason=reason,
        **baseline_fields(message.baseline),
        **(llm_fields(answer) if answer else {}),
    )


def review_message(message: NeedsLLMMessage, result: ResultRecord, llm: LLMOutput | None) -> ReviewMessage:
    # Stored as plain LLMOutput, which reads back from JSON without the allowed lists
    llm_output = LLMOutput(**llm.model_dump()) if llm else None

    return ReviewMessage(**message.model_dump(), llm=llm_output, review_reason=result.review_reason)


def keyword_urgency_fields(narrative: str) -> dict[str, Any]:
    urgency, term = keyword_urgency(narrative)
    reason = f'Keyword rule: mentions "{term}"' if term else "Keyword rule: no urgent terms"

    return {"urgency": urgency, "urgency_reason": reason}


def baseline_fields(guess: BaselineGuess) -> dict[str, Any]:
    return {
        "baseline_product": guess.product,
        "baseline_product_conf": guess.product_confidence,
        "baseline_issue": guess.issue,
        "baseline_issue_conf": guess.issue_confidence,
        "baseline_version": guess.model_version,
    }


def llm_fields(answer: LLMAnswer) -> dict[str, Any]:
    return {
        "llm_model": answer.model,
        "input_tokens": answer.input_tokens,
        "output_tokens": answer.output_tokens,
        "cost_usd": answer.cost_usd,
    }
