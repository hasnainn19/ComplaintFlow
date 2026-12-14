"""Response models used by more than one part of the API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from pipeline.db import ComplaintView
from pipeline.schemas import DecidedBy, EnrichmentRecord, ResultRecord, ResultStatus, ReviewReason, Urgency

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


class TimelineOut(BaseModel):
    """When each step happened; a step that has not happened yet is None."""

    received_at: datetime
    classified_at: datetime | None = None
    summarised_at: datetime | None = None
    reviewed_at: datetime | None = None


class ComplaintOut(BaseModel):
    complaint_id: str
    narrative: str
    date_received: date | None = None
    company: str | None = None
    state: str | None = None
    source: str
    received_at: datetime
    status: Literal["queued"] | ResultStatus
    result: ResultOut | None = None
    # None until the enrichment worker has saved one, or if it never will (daily cap, LLM unavailable)
    enrichment: EnrichmentOut | None = None
    timeline: TimelineOut


class RecentComplaintOut(BaseModel):
    complaint_id: str
    narrative_preview: str
    source: str
    received_at: datetime
    status: Literal["queued"] | ResultStatus
    result: ResultOut | None = None
    enrichment: EnrichmentOut | None = None


class RecentComplaintsOut(BaseModel):
    """One page of recent complaints, and how many the filter picks in all."""

    items: list[RecentComplaintOut]
    total: int


def to_timeline_out(
    received_at: datetime, result: ResultRecord | None, enrichment: EnrichmentRecord | None
) -> TimelineOut:
    # A person's decision updates the result row, so its last update is when it was reviewed
    reviewed = result is not None and result.decided_by == "human"

    return TimelineOut(
        received_at=received_at,
        classified_at=result.created_at if result else None,
        summarised_at=enrichment.created_at if enrichment else None,
        reviewed_at=result.updated_at if reviewed else None,
    )


def to_recent_complaint_out(view: ComplaintView) -> RecentComplaintOut:
    complaint = view.complaint

    return RecentComplaintOut(
        complaint_id=complaint["complaint_id"],
        narrative_preview=complaint["narrative"][:NARRATIVE_PREVIEW_CHARS],
        source=complaint["source"],
        received_at=complaint["received_at"],
        status=view.result.status if view.result else "queued",
        result=to_result_out(view.result) if view.result else None,
        enrichment=to_enrichment_out(view.enrichment) if view.enrichment else None,
    )


class ReviewItemOut(BaseModel):
    """A complaint to check, in full, with the classifier's answer and the LLM's summary."""

    complaint_id: str
    narrative: str
    company: str | None = None
    state: str | None = None
    source: str
    received_at: datetime
    result: ResultOut
    enrichment: EnrichmentOut | None = None


class ReviewQueueOut(BaseModel):
    """One page of the review queue, and how many complaints are waiting in all."""

    items: list[ReviewItemOut]
    total: int


def to_review_item_out(view: ComplaintView) -> ReviewItemOut:
    complaint = view.complaint

    return ReviewItemOut(
        complaint_id=complaint["complaint_id"],
        narrative=complaint["narrative"],
        company=complaint["company"],
        state=complaint["state"],
        source=complaint["source"],
        received_at=complaint["received_at"],
        result=to_result_out(view.result),
        enrichment=to_enrichment_out(view.enrichment) if view.enrichment else None,
    )


class StatsOut(BaseModel):
    """Complaint counts, LLM use and cost, and median processing times."""

    complaints: int
    classified: int
    needs_review: int
    reviewed: int
    enriched: int

    llm_calls_today: int
    llm_daily_cap: int
    llm_cost_today_usd: float
    llm_cost_total_usd: float

    # Over the last 24 hours; None if nothing was processed in that time
    median_classification_ms: float | None
    median_enrichment_ms: float | None


class ApproachOut(BaseModel):
    """One approach's scores on the evaluation sample."""

    approach: str
    label: str
    in_use: bool
    sample_size: int
    run_at: datetime

    product_accuracy: float
    issue_accuracy: float
    issue_macro_f1: float
    cost_per_1000_usd: float
    median_ms: float
    p95_ms: float


class ConfusionMatrixOut(BaseModel):
    """matrix[i][j] counts complaints whose true product is labels[i] and that were classified as labels[j]."""

    labels: list[str]
    matrix: list[list[int]]


class ThresholdRowOut(BaseModel):
    """What sending every answer below this confidence to review gives; None where nothing is left to score."""

    threshold: float
    review_rate: float
    kept_product_accuracy: float | None
    kept_issue_accuracy: float | None
    kept_issue_macro_f1: float | None
    reviewed_issue_accuracy: float | None


class ConfidenceThresholdOut(BaseModel):
    current_threshold: float
    rows: list[ThresholdRowOut]


class EvalSummaryOut(BaseModel):
    approaches: list[ApproachOut]
    # The product answers of the approach in use, on the same evaluation sample
    product_confusion: ConfusionMatrixOut | None
    confidence_threshold: ConfidenceThresholdOut | None
