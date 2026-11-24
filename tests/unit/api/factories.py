"""Rows and records as the database returns them, for the API tests."""

from __future__ import annotations

from datetime import date, datetime, timezone

from pipeline.schemas import EnrichmentRecord, ResultRecord

NARRATIVE = "I was charged a late fee even though I paid on time."


def stored_complaint(complaint_id: str = "8123456") -> dict:
    """A complaints-table row as the database returns it, including the evaluation labels."""

    return {
        "complaint_id": complaint_id,
        "narrative": NARRATIVE,
        "date_received": date(2026, 7, 1),
        "company": "EXAMPLE BANK",
        "state": "DE",
        "tags": [],
        "source": "replay",
        "true_product": "Credit card",
        "true_issue": "Fees or interest",
        "received_at": datetime(2026, 11, 16, 2, 0, tzinfo=timezone.utc),
    }


def make_enrichment(complaint_id: str = "8123456") -> EnrichmentRecord:
    return EnrichmentRecord(
        complaint_id=complaint_id,
        narrative_hash="abc",
        urgency="medium",
        urgency_reason="A fee was charged, but no money is at immediate risk.",
        summary="The customer was charged a late fee despite paying on time.",
        llm_model="gpt-6-luna",
        input_tokens=400,
        output_tokens=60,
        cost_usd=0.00007,
    )


def make_result(status: str = "done") -> ResultRecord:
    return ResultRecord(
        complaint_id="8123456",
        product="Credit card",
        issue="Fees or interest",
        confidence=0.21 if status == "needs_review" else 0.88,
        model_version="classifier-v1",
        decided_by="model",
        status=status,
        review_reason="low_confidence" if status == "needs_review" else None,
    )

