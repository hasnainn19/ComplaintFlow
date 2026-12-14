"""Pipeline totals and evaluation scores: GET /stats and GET /evals/summary."""

from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends

from api.dependencies import get_conn
from api.eval_summary import load_summary
from api.models import EvalSummaryOut, StatsOut
from pipeline.config import get_settings
from pipeline.db import pipeline_stats

router = APIRouter()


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
