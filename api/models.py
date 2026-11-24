"""Response models used by more than one part of the API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from pipeline.schemas import DecidedBy, EnrichmentRecord, ResultRecord, ReviewReason, Urgency

# Enough of a complaint to recognise it on a card; the full text comes from GET /complaints/{id}
NARRATIVE_PREVIEW_CHARS = 280


class ResultOut(BaseModel):
    """The classification as shown to callers."""

    product: str
    issue: str
    confidence: float
    decided_by: DecidedBy
    review_reason: ReviewReason | None = None
    decided_at: datetime | None = None


class EnrichmentOut(BaseModel):
    """The LLM's summary and urgency as shown to callers; costs and token counts stay internal."""

    urgency: Urgency
    urgency_reason: str
    summary: str


def to_result_out(result: ResultRecord) -> ResultOut:
    return ResultOut(
        product=result.product,
        issue=result.issue,
        confidence=result.confidence,
        decided_by=result.decided_by,
        review_reason=result.review_reason,
        decided_at=result.updated_at or result.created_at,
    )


def to_enrichment_out(enrichment: EnrichmentRecord) -> EnrichmentOut:
    return EnrichmentOut(
        urgency=enrichment.urgency,
        urgency_reason=enrichment.urgency_reason,
        summary=enrichment.summary,
    )

