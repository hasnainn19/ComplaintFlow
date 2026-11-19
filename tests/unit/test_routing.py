"""Unit tests for pipeline/routing.py."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from pipeline.classifiers.llm import LLMAnswer
from pipeline.routing import (
    baseline_confidence,
    baseline_is_confident,
    fallback_to_baseline,
    llm_result,
    review_message,
    review_reason_for,
    route,
)
from pipeline.schemas import (
    BaselineGuess,
    ComplaintMessage,
    LLMClassification,
    NeedsLLMMessage,
    ResultRecord,
    ReviewMessage,
)

COMPLAINT = ComplaintMessage(
    complaint_id="8123456",
    narrative="I was charged a late fee even though I paid on time.",
    source="replay",
    enqueued_at=datetime(2026, 11, 20, 15, 0, tzinfo=timezone.utc),
)


def make_guess(product_confidence: float, issue_confidence: float, product: str = "Credit card") -> BaselineGuess:
    return BaselineGuess(
        product=product,
        product_confidence=product_confidence,
        issue="Fees or interest",
        issue_confidence=issue_confidence,
        model_version="baseline-v1",
    )


def test_baseline_confidence_is_the_geometric_mean():
    assert baseline_confidence(make_guess(0.9, 0.4)) == pytest.approx(0.6)
    assert baseline_confidence(make_guess(0.7, 0.7)) == pytest.approx(0.7)


@pytest.mark.parametrize(
    ("product_confidence", "issue_confidence", "known_pair", "expected"),
    [
        (0.90, 0.90, True, True),
        (0.40, 0.40, True, True),  # the threshold itself counts as confident
        (0.80, 0.20, True, True),  # a very sure product makes up for a less sure issue
        (0.30, 0.25, True, False),  # both shaky
        (0.95, 0.10, True, False),  # issue too weak for the product to make up for
        (0.90, 0.90, False, False),  # pair never seen in training
    ],
)
def test_baseline_is_confident(product_confidence, issue_confidence, known_pair, expected):
    guess = make_guess(product_confidence, issue_confidence)

    assert baseline_is_confident(guess, known_pair, threshold=0.40) is expected


def test_confident_guess_becomes_a_baseline_result():
    result = route(COMPLAINT, make_guess(0.95, 0.90), known_pair=True, threshold=0.80)

    assert isinstance(result, ResultRecord)
    assert result.complaint_id == "8123456"
    assert (result.product, result.issue) == ("Credit card", "Fees or interest")
    assert (result.decided_by, result.status) == ("baseline", "done")
    assert result.baseline_issue_conf == 0.90
    assert result.baseline_version == "baseline-v1"
    assert result.cost_usd == 0.0
    assert result.urgency == "medium"
    assert result.urgency_reason == 'Keyword rule: mentions "late fee"'


def test_unsure_guess_is_sent_on_with_the_complaint_and_guess():
    guess = make_guess(0.95, 0.56)

    message = route(COMPLAINT, guess, known_pair=True, threshold=0.80)

    assert isinstance(message, NeedsLLMMessage)
    assert message.complaint_id == COMPLAINT.complaint_id
    assert message.narrative == COMPLAINT.narrative
    assert message.baseline == guess


ALLOWED_ISSUES = {"Credit card": ["Fees or interest"], "Mortgage": ["Payoff"]}


def make_classification(confidence: float = 0.85, product: str = "Credit card") -> LLMClassification:
    return LLMClassification.model_validate(
        {
            "product": product,
            "issue": "Fees or interest" if product == "Credit card" else "Payoff",
            "urgency": "high",
            "urgency_reason": "Money is at immediate risk.",
            "summary": "The customer was charged a late fee.",
            "confidence": confidence,
        },
        context={"allowed_issues": ALLOWED_ISSUES},
    )


def make_answer(classification: LLMClassification | None) -> LLMAnswer:
    return LLMAnswer(
        classification=classification, model="gpt-6-luna", input_tokens=1000, output_tokens=100, cost_usd=0.00015
    )


def needs_llm(guess: BaselineGuess) -> NeedsLLMMessage:
    return NeedsLLMMessage(**COMPLAINT.model_dump(), baseline=guess)


@pytest.mark.parametrize(
    ("llm_confidence", "baseline_product", "baseline_confidence", "expected"),
    [
        (0.85, "Credit card", 0.95, None),  # agrees
        (0.59, "Credit card", 0.95, "low_llm_confidence"),
        (0.60, "Credit card", 0.95, None),  # the threshold itself is confident enough
        (0.85, "Mortgage", 0.60, "disagreement"),  # baseline fairly sure of another product
        (0.85, "Mortgage", 0.59, None),  # baseline too unsure to count as disagreeing
    ],
)
def test_review_reason_for(llm_confidence, baseline_product, baseline_confidence, expected):
    guess = make_guess(baseline_confidence, 0.5, product=baseline_product)

    assert review_reason_for(make_classification(llm_confidence), guess, threshold=0.60) == expected


def test_confident_llm_answer_is_done():
    result = llm_result(needs_llm(make_guess(0.95, 0.5)), make_answer(make_classification()), threshold=0.60)

    assert (result.decided_by, result.status, result.review_reason) == ("llm", "done", None)
    assert (result.urgency, result.summary) == ("high", "The customer was charged a late fee.")
    assert result.llm_confidence == 0.85
    assert (result.llm_model, result.input_tokens, result.cost_usd) == ("gpt-6-luna", 1000, 0.00015)
    assert result.baseline_product_conf == 0.95


def test_unsure_llm_answer_goes_to_review():
    answer = make_answer(make_classification(confidence=0.40))

    result = llm_result(needs_llm(make_guess(0.95, 0.5)), answer, threshold=0.60)

    assert (result.decided_by, result.status, result.review_reason) == ("llm", "needs_review", "low_llm_confidence")


def test_unavailable_llm_falls_back_to_the_baseline_answer():
    result = fallback_to_baseline(needs_llm(make_guess(0.70, 0.5)), "llm_unavailable")

    assert (result.decided_by, result.status, result.review_reason) == ("baseline_fallback", "needs_review", "llm_unavailable")
    assert (result.product, result.issue) == ("Credit card", "Fees or interest")
    assert result.baseline_product_conf == 0.70
    assert result.urgency_reason == 'Keyword rule: mentions "late fee"'
    assert result.cost_usd == 0.0
    assert result.llm_model is None


def test_invalid_output_fallback_keeps_what_the_calls_cost():
    result = fallback_to_baseline(needs_llm(make_guess(0.70, 0.5)), "invalid_output", make_answer(None))

    assert (result.decided_by, result.review_reason) == ("baseline_fallback", "invalid_output")
    assert (result.llm_model, result.output_tokens, result.cost_usd) == ("gpt-6-luna", 100, 0.00015)


def test_review_message_carries_the_complaint_the_llm_answer_and_the_reason():
    message = needs_llm(make_guess(0.95, 0.5))
    classification = make_classification(confidence=0.40)
    result = llm_result(message, make_answer(classification), threshold=0.60)

    review = review_message(message, result, classification)

    assert isinstance(review, ReviewMessage)
    assert review.narrative == COMPLAINT.narrative
    assert review.llm.confidence == 0.40
    assert review.review_reason == "low_llm_confidence"
    # Reads back from JSON, as the review topic's consumers will
    assert ReviewMessage.model_validate_json(review.model_dump_json()) == review
