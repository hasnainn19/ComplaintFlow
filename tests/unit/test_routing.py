"""Unit tests for pipeline/routing.py."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from pipeline.routing import baseline_is_confident, route
from pipeline.schemas import BaselineGuess, ComplaintMessage, NeedsLLMMessage, ResultRecord

COMPLAINT = ComplaintMessage(
    complaint_id="8123456",
    narrative="I was charged a late fee even though I paid on time.",
    source="replay",
    enqueued_at=datetime(2026, 11, 20, 15, 0, tzinfo=timezone.utc),
)


def make_guess(product_confidence: float, issue_confidence: float) -> BaselineGuess:
    return BaselineGuess(
        product="Credit card",
        product_confidence=product_confidence,
        issue="Fees or interest",
        issue_confidence=issue_confidence,
        model_version="baseline-v1",
    )


@pytest.mark.parametrize(
    ("product_confidence", "issue_confidence", "known_pair", "expected"),
    [
        (0.95, 0.90, True, True),
        (0.80, 0.80, True, True),  # the threshold itself counts as confident
        (0.95, 0.56, True, False),  # weak issue
        (0.60, 0.95, True, False),  # weak product
        (0.95, 0.90, False, False),  # pair never seen in training
    ],
)
def test_baseline_is_confident(product_confidence, issue_confidence, known_pair, expected):
    guess = make_guess(product_confidence, issue_confidence)

    assert baseline_is_confident(guess, known_pair, threshold=0.80) is expected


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
