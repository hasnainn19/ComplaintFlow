"""Pipeline totals and evaluation scores: GET /stats and GET /evals/summary."""

from __future__ import annotations

from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.dependencies import get_conn
from api.eval_summary import load_summary
from pipeline.config import get_settings
from pipeline.db import pipeline_stats

router = APIRouter()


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


@router.get("/stats", response_model=StatsOut)
def get_stats(conn: psycopg.Connection = Depends(get_conn)) -> StatsOut:
    """Totals for the whole pipeline. Today means since midnight UTC, when the daily LLM cap resets."""

    return StatsOut(**pipeline_stats(conn), llm_daily_cap=get_settings().llm_daily_cap)


@router.get("/evals/summary", response_model=EvalSummaryOut)
def get_eval_summary() -> EvalSummaryOut:
    """The scores of every approach compared on the same evaluation sample, the confusion matrix of the
    classifier's product answers on it, and the confidence threshold sweep.
    """

    return EvalSummaryOut.model_validate(load_summary())
