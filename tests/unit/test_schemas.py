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
    Enrichment,
    FailedMessage,
    ResultRecord,
    RetryInfo,
    ReviewMessage,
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


def test_review_message_carries_the_complaint_and_the_prediction():
    message = ReviewMessage(
        **make_complaint().model_dump(),
        product="Credit card",
        issue="Fees or interest",
        confidence=0.21,
        model_version="classifier-v1",
        review_reason="low_confidence",
    )

    assert ReviewMessage.model_validate_json(message.model_dump_json()) == message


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


def enrichment_answer(**overrides) -> str:
    fields = {
        "urgency": "medium",
        "urgency_reason": "A late fee was charged, but no money is at immediate risk.",
        "summary": "The customer was charged a late fee despite paying on time.",
    }
    fields.update(overrides)

    return json.dumps(fields)


def test_enrichment_answer_is_accepted():
    enrichment = Enrichment.model_validate_json(enrichment_answer())

    assert enrichment.urgency == "medium"


@pytest.mark.parametrize(
    "overrides",
    [{"urgency": "urgent"}, {"summary": "x" * 301}, {"urgency_reason": "x" * 201}, {"notes": "extra"}],
)
def test_invalid_enrichment_answer_is_rejected(overrides):
    with pytest.raises(ValidationError):
        Enrichment.model_validate_json(enrichment_answer(**overrides))
