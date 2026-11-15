"""Message formats for the Kafka topics, shared by everything that produces or consumes them.

Every message carries schema_version so a future format change can be detected
instead of silently misread.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1

Urgency = Literal["low", "medium", "high"]
DecidedBy = Literal["baseline", "llm", "human", "fallback"]
ResultStatus = Literal["done", "needs_review"]
ReviewReason = Literal["low_llm_confidence", "disagreement", "invalid_output"]


class Message(BaseModel):
    """Base for all messages: unknown fields are rejected so typos fail loudly."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = SCHEMA_VERSION


class ComplaintMessage(Message):
    """A new complaint, as sent to complaints.raw."""

    complaint_id: str
    narrative: str
    date_received: date | None = None
    company: str | None = None
    state: str | None = None
    tags: list[str] = Field(default_factory=list)
    source: Literal["replay", "api"]
    enqueued_at: datetime


class BaselineGuess(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: str
    product_confidence: float = Field(ge=0.0, le=1.0)
    issue: str
    issue_confidence: float = Field(ge=0.0, le=1.0)
    model_version: str


class NeedsLLMMessage(ComplaintMessage):
    """A complaint the baseline was unsure about, as sent to complaints.needs_llm."""

    baseline: BaselineGuess


class ResultRecord(BaseModel):
    """One row of the results table."""

    model_config = ConfigDict(extra="forbid")

    complaint_id: str
    product: str
    issue: str
    urgency: Urgency | None = None
    urgency_reason: str | None = None
    summary: str | None = None

    decided_by: DecidedBy
    status: ResultStatus
    review_reason: ReviewReason | None = None

    baseline_product: str | None = None
    baseline_product_conf: float | None = None
    baseline_issue: str | None = None
    baseline_issue_conf: float | None = None
    baseline_version: str | None = None

    llm_model: str | None = None
    llm_confidence: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None

    cost_usd: float = 0.0
    latency_ms: int | None = None

    created_at: datetime | None = None
    updated_at: datetime | None = None


class ClassifiedEvent(Message):
    """Published to complaints.classified whenever a result is saved or changed."""

    complaint_id: str
    event: Literal["created", "reviewed"]
    result: ResultRecord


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
