"""Reviewing complaints the classifier was unsure about.

Anyone can read the queue and the choices; deciding needs a reviewer token.
"""

from __future__ import annotations

import logging
from datetime import datetime
from functools import lru_cache

import psycopg
from confluent_kafka import Producer
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from api.auth import require_reviewer
from api.dependencies import get_conn, get_producer
from api.models import EnrichmentOut, ResultOut, to_enrichment_out, to_result_out
from pipeline.config import get_settings
from pipeline.db import ComplaintView, get_result, record_review, review_queue, review_queue_size
from pipeline.kafka import TOPIC_CLASSIFIED, KafkaDeliveryError, send
from pipeline.labels import load_pairs
from pipeline.schemas import ClassifiedEvent, ReviewAction

log = logging.getLogger("api")

router = APIRouter()

# The demo has one shared reviewer sign-in, so every decision is saved under this name
REVIEWER = "demo"


class LabelOptionOut(BaseModel):
    """A product and the issues the classifier pairs with it."""

    product: str
    issues: list[str]


class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: str
    issue: str


class ReviewOut(BaseModel):
    complaint_id: str
    action: ReviewAction
    result: ResultOut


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


@lru_cache
def allowed_pairs() -> list[tuple[str, str]]:
    """The product-issue pairs the classifier can give, which are also what a reviewer may choose."""

    return load_pairs(get_settings().classifier_model_dir)


def get_allowed_pairs() -> list[tuple[str, str]]:
    try:
        return allowed_pairs()
    except FileNotFoundError:
        log.exception("Classifier metadata not found")
        raise HTTPException(
            status_code=503, detail="Review choices are unavailable: the classifier is not downloaded"
        )


@router.get("/review/queue", response_model=ReviewQueueOut)
def get_review_queue(
    limit: int = Query(default=10, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    conn: psycopg.Connection = Depends(get_conn),
) -> ReviewQueueOut:
    """Complaints waiting for review, oldest first, a page at a time.

    Anyone can read the queue; deciding needs a reviewer token.
    """

    return ReviewQueueOut(
        items=[to_review_item_out(view) for view in review_queue(conn, limit, offset)],
        total=review_queue_size(conn),
    )


@router.get(
    "/review/labels",
    response_model=list[LabelOptionOut],
    responses={503: {"description": "The classifier's files are not on the server"}},
)
def get_review_labels() -> list[LabelOptionOut]:
    """Every product a reviewer can choose, each with the issues it can be paired with."""

    issues_by_product: dict[str, list[str]] = {}
    for product, issue in get_allowed_pairs():
        issues_by_product.setdefault(product, []).append(issue)

    return [LabelOptionOut(product=product, issues=issues) for product, issues in issues_by_product.items()]


@router.post(
    "/review/{complaint_id}",
    response_model=ReviewOut,
    dependencies=[Depends(require_reviewer)],
    responses={
        401: {"description": "No valid reviewer token"},
        404: {"description": "No classified complaint with this ID"},
        409: {"description": "The complaint is not waiting for review"},
        422: {"description": "Not a product and issue pair the classifier uses"},
    },
)
def review_complaint(
    complaint_id: str,
    body: ReviewIn,
    conn: psycopg.Connection = Depends(get_conn),
    producer: Producer = Depends(get_producer),
) -> ReviewOut:
    """Confirm the classifier's answer, or correct it to another product and issue.

    Send the classifier's own product and issue to confirm it.
    """

    if (body.product, body.issue) not in get_allowed_pairs():
        raise HTTPException(status_code=422, detail="Not a product and issue pair the classifier uses")

    decision = record_review(conn, complaint_id, body.product, body.issue, REVIEWER)
    if decision is None:
        if get_result(conn, complaint_id) is None:
            raise HTTPException(status_code=404, detail="No classified complaint with this ID")

        raise HTTPException(status_code=409, detail="This complaint is not waiting for review")

    result, action = decision

    event = ClassifiedEvent(complaint_id=complaint_id, event="reviewed", result=result)

    # The decision is already saved, so a failed send is logged rather than reported as an error
    try:
        send(producer, TOPIC_CLASSIFIED, complaint_id, event)
    except KafkaDeliveryError:
        log.exception("Could not publish the review of complaint %s", complaint_id)

    return ReviewOut(complaint_id=complaint_id, action=action, result=to_result_out(result))
