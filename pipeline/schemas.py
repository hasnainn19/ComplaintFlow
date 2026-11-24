"""Message formats for the Kafka topics, shared by everything that produces or consumes them.

Every message carries schema_version so a future format change can be detected
instead of silently misread.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

SCHEMA_VERSION = 1

Urgency = Literal["low", "medium", "high"]
DecidedBy = Literal["model", "human"]
ResultStatus = Literal["done", "needs_review"]
ReviewReason = Literal["low_confidence"]
ReviewAction = Literal["confirmed", "corrected"]


def blank_to_none(value: Any) -> Any:
    if isinstance(value, str) and not value.strip():
        return None

    return value


# Blank text counts as no value, so every way a complaint comes in stores it as null
OptionalText = Annotated[str | None, BeforeValidator(blank_to_none)]


class Message(BaseModel):
    """Base for all messages: unknown fields are rejected so typos fail loudly."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = SCHEMA_VERSION


class ComplaintMessage(Message):
    """A new complaint, as sent to complaints.raw."""

    complaint_id: str
    narrative: str
    date_received: date | None = None
    company: OptionalText = None
    state: OptionalText = None
    tags: list[str] = Field(default_factory=list)
    source: Literal["replay", "api", "sample", "feed"]
    enqueued_at: datetime


class Enrichment(BaseModel):
    """The LLM's summary and urgency for one complaint."""

    model_config = ConfigDict(extra="forbid")

    urgency: Urgency
    urgency_reason: str = Field(max_length=200)
    summary: str = Field(max_length=300)


class EnrichmentRecord(Enrichment):
    """One row of the enrichments table."""

    complaint_id: str
    narrative_hash: str

    llm_model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_ms: int | None = None

    created_at: datetime | None = None


class ReviewMessage(ComplaintMessage):
    """A complaint the classifier was unsure about, as sent to complaints.review."""

    product: str
    issue: str
    confidence: float = Field(ge=0.0, le=1.0)
    model_version: str
    review_reason: ReviewReason


class ResultRecord(BaseModel):
    """One row of the results table."""

    model_config = ConfigDict(extra="forbid")

    complaint_id: str
    product: str
    issue: str

    # The classifier's probability for the chosen pair, and which model gave it
    confidence: float = Field(ge=0.0, le=1.0)
    model_version: str

    decided_by: DecidedBy
    status: ResultStatus
    review_reason: ReviewReason | None = None

    latency_ms: int | None = None

    created_at: datetime | None = None
    updated_at: datetime | None = None


class ClassifiedEvent(Message):
    """Published to complaints.classified whenever a result is saved or changed."""

    complaint_id: str
    event: Literal["created", "reviewed"]
    result: ResultRecord


class EnrichedEvent(Message):
    """Published to complaints.enriched whenever a summary and urgency are saved."""

    complaint_id: str
    enrichment: EnrichmentRecord


class RetryInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt: int = Field(ge=1)
    target_topic: str
    last_error: str
    not_before: datetime


class FailedMessage(Message):
    """A message that failed processing, as sent to complaints.retry or complaints.dlq.

    The original message is kept unchanged so it can be sent back exactly as it was.
    """

    message: dict[str, Any]
    retry: RetryInfo
