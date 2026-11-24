"""Unit tests for pipeline/schemas.py."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from pipeline.schemas import (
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


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_company_and_state_become_none(blank):
    complaint = make_complaint(company=blank, state=blank)

    assert (complaint.company, complaint.state) == (None, None)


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


def test_classified_event_wraps_a_result():
    result = ResultRecord(
        complaint_id="8123456",
        product="Credit card",
        issue="Fees or interest",
        confidence=0.91,
        model_version="classifier-v1",
        decided_by="model",
        status="done",
    )

    event = ClassifiedEvent(complaint_id="8123456", event="created", result=result)

    assert ClassifiedEvent.model_validate_json(event.model_dump_json()) == event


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
