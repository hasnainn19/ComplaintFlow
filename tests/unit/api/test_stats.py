"""Unit tests for GET /stats and GET /evals/summary."""

from __future__ import annotations

from api.routes import stats
from pipeline.config import Settings


def test_stats_include_the_daily_llm_cap(make_app, monkeypatch):
    app = make_app()
    app.stats = {
        "complaints": 1000,
        "classified": 998,
        "needs_review": 74,
        "reviewed": 3,
        "enriched": 808,
        "stages": {"received": 2, "classified": 190, "summarised": 732, "review": 74, "reviewed": 3},
        "llm_calls_today": 500,
        "llm_cost_today_usd": 0.036,
        "llm_cost_total_usd": 0.058,
        "median_classification_ms": 231.0,
        "median_enrichment_ms": None,
    }
    monkeypatch.setattr(stats, "get_settings", lambda: Settings(_env_file=None, llm_daily_cap=500))

    body = app.client.get("/stats").json()

    assert (body["classified"], body["needs_review"], body["reviewed"]) == (998, 74, 3)
    assert (body["llm_calls_today"], body["llm_daily_cap"]) == (500, 500)
    assert body["median_enrichment_ms"] is None
    assert body["stages"]["review"] == 74


def test_eval_summary_lists_every_approach_and_the_threshold_sweep(make_app):
    body = make_app().client.get("/evals/summary").json()

    in_use = [entry for entry in body["approaches"] if entry["in_use"]]
    assert [entry["approach"] for entry in in_use] == ["classifier"]
    assert in_use[0]["sample_size"] == 1000
    assert body["confidence_threshold"]["rows"][0]["threshold"] == 0.0

