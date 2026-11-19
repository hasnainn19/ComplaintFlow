"""Unit tests for pipeline/schemas.py."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from pipeline.schemas import (
    BaselineGuess,
    ClassifiedEvent,
    ComplaintMessage,
    FailedMessage,
    LLMClassification,
    NeedsLLMMessage,
    ResultRecord,
    RetryInfo,
)

NOW = datetime(2026, 11, 20, 15, 4, 5, tzinfo=timezone.utc)


def make_complaint(**overrides) -> ComplaintMessage:
    fields = {
        "complaint_id": "8123456",
        "narrative": "I was charged a late fee even though I paid on time.",
        "date_received": date(2026, 3, 2),
        "company": "EXAMPLE BANK",
        "state": "DE",
        "source": "replay",
        "enqueued_at": NOW,
    }
    fields.update(overrides)

    return ComplaintMessage(**fields)


def test_complaint_round_trips_through_json():
    complaint = make_complaint(tags=["Servicemember"])

    restored = ComplaintMessage.model_validate_json(complaint.model_dump_json())

    assert restored == complaint
    assert restored.schema_version == 1


def test_unknown_source_is_rejected():
    with pytest.raises(ValidationError):
        make_complaint(source="email")


def test_unknown_fields_are_rejected():
    payload = make_complaint().model_dump(mode="json")
    payload["narative"] = "typo in the field name"

    with pytest.raises(ValidationError):
        ComplaintMessage.model_validate(payload)


def test_needs_llm_message_carries_the_baseline_guess():
    guess = BaselineGuess(
        product="Credit card",
        product_confidence=0.54,
        issue="Fees or interest",
        issue_confidence=0.31,
        model_version="baseline-v1",
    )

    message = NeedsLLMMessage(**make_complaint().model_dump(), baseline=guess)

    assert message.baseline.product == "Credit card"
    assert NeedsLLMMessage.model_validate_json(message.model_dump_json()) == message


def test_a_baseline_guess_without_top_pairs_still_reads():
    payload = {
        "product": "Credit card",
        "product_confidence": 0.54,
        "issue": "Fees or interest",
        "issue_confidence": 0.31,
        "model_version": "baseline-v1",
    }

    assert BaselineGuess.model_validate(payload).top_pairs == []


@pytest.mark.parametrize(
    ("product_confidence", "issue_confidence", "expected"),
    [(0.9, 0.4, 0.6), (0.7, 0.7, 0.7)],
)
def test_baseline_confidence_is_the_geometric_mean(product_confidence, issue_confidence, expected):
    guess = BaselineGuess(
        product="Credit card",
        product_confidence=product_confidence,
        issue="Fees or interest",
        issue_confidence=issue_confidence,
        model_version="baseline-v1",
    )

    assert guess.confidence == pytest.approx(expected)


def test_confidence_must_be_between_zero_and_one():
    with pytest.raises(ValidationError):
        BaselineGuess(
            product="Credit card",
            product_confidence=1.2,
            issue="Fees or interest",
            issue_confidence=0.3,
            model_version="baseline-v1",
        )


def test_classified_event_wraps_a_result():
    result = ResultRecord(
        complaint_id="8123456",
        product="Credit card",
        issue="Fees or interest",
        decided_by="baseline",
        status="done",
    )

    event = ClassifiedEvent(complaint_id="8123456", event="created", result=result)

    assert ClassifiedEvent.model_validate_json(event.model_dump_json()) == event
    assert event.result.cost_usd == 0.0


def test_failed_message_keeps_the_original_unchanged():
    original = make_complaint().model_dump(mode="json")
    retry = RetryInfo(
        attempt=2,
        target_topic="complaints.raw",
        last_error="TimeoutError",
        not_before=NOW,
    )

    failed = FailedMessage(message=original, retry=retry)
    restored = FailedMessage.model_validate_json(failed.model_dump_json())

    assert restored.message == original
    assert ComplaintMessage.model_validate(restored.message) == make_complaint()


ALLOWED_ISSUES = {
    "Credit card": ["Fees or interest", "Problem with a purchase shown on your statement"],
    "Debt collection": ["Attempts to collect debt not owed"],
}


def llm_answer(**overrides) -> str:
    fields = {
        "product": "Credit card",
        "issue": "Fees or interest",
        "urgency": "medium",
        "urgency_reason": "A late fee was charged, but no money is at immediate risk.",
        "summary": "The customer was charged a late fee despite paying on time.",
        "confidence": 0.9,
    }
    fields.update(overrides)

    return json.dumps(fields)


def parse_llm_answer(text: str) -> LLMClassification:
    return LLMClassification.model_validate_json(text, context={"allowed_issues": ALLOWED_ISSUES})


def test_llm_answer_with_allowed_product_and_issue_is_accepted():
    answer = parse_llm_answer(llm_answer())

    assert answer.product == "Credit card"
    assert answer.issue == "Fees or interest"
    assert answer.confidence == 0.9


def test_llm_answer_with_unknown_product_is_rejected():
    with pytest.raises(ValidationError, match="unknown product"):
        parse_llm_answer(llm_answer(product="Pet insurance"))


def test_llm_answer_with_issue_from_another_product_is_rejected():
    with pytest.raises(ValidationError, match="not allowed for product"):
        parse_llm_answer(llm_answer(issue="Attempts to collect debt not owed"))


@pytest.mark.parametrize("confidence", [-0.1, 1.5])
def test_llm_answer_with_confidence_out_of_range_is_rejected(confidence):
    with pytest.raises(ValidationError):
        parse_llm_answer(llm_answer(confidence=confidence))


def test_llm_answer_with_extra_field_is_rejected():
    text = json.dumps({**json.loads(llm_answer()), "notes": "extra"})

    with pytest.raises(ValidationError):
        parse_llm_answer(text)


def test_llm_answer_that_is_not_json_is_rejected():
    with pytest.raises(ValidationError):
        parse_llm_answer("The product is Credit card.")


def test_llm_answer_without_allowed_lists_is_a_bug_not_a_validation_error():
    with pytest.raises(RuntimeError, match="allowed_issues"):
        LLMClassification.model_validate_json(llm_answer())
