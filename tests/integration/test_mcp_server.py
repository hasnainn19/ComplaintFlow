"""Integration tests for the MCP server's tools against a real PostgreSQL started in Docker."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone

import pytest
from mcp import Client

from api import mcp_server
from pipeline import db
from pipeline.config import Settings
from pipeline.schemas import ComplaintMessage, EnrichmentRecord, ResultRecord

pytestmark = pytest.mark.integration

NARRATIVE = "I was charged a late fee even though I paid on time."


@pytest.fixture(autouse=True)
def tools_use_the_test_database(database_url, monkeypatch):
    settings = Settings(_env_file=None, database_url=database_url)
    monkeypatch.setattr(mcp_server, "get_settings", lambda: settings)


def call_tool(name: str, arguments: dict | None = None) -> dict:
    """Call a tool through an MCP client and return its structured answer."""

    async def scenario():
        async with Client(mcp_server.server) as client:
            return await client.call_tool(name, arguments or {})

    result = asyncio.run(scenario())
    assert not result.is_error, result.content

    return result.structured_content


def save_complaint_waiting_for_review(conn, complaint_id: str = "8123456") -> None:
    """A complaint the classifier was unsure about, with its CFPB labels and an LLM summary."""

    complaint = ComplaintMessage(
        complaint_id=complaint_id,
        narrative=NARRATIVE,
        date_received=date(2026, 3, 2),
        company="EXAMPLE BANK",
        state="DE",
        source="replay",
        enqueued_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
    )
    result = ResultRecord(
        complaint_id=complaint_id,
        product="Credit card",
        issue="Fees or interest",
        confidence=0.21,
        model_version="classifier-v1",
        decided_by="model",
        status="needs_review",
        review_reason="low_confidence",
    )
    enrichment = EnrichmentRecord(
        complaint_id=complaint_id,
        narrative_hash=db.narrative_hash(NARRATIVE),
        urgency="high",
        urgency_reason="The customer may be charged again this month.",
        summary="The customer was charged a late fee despite paying on time.",
        llm_model="gpt-6-luna",
        input_tokens=300,
        output_tokens=60,
        cost_usd=0.00006,
    )

    db.insert_complaint(conn, complaint, true_product="Credit card", true_issue="Fees or interest")
    db.insert_result(conn, result)
    db.insert_enrichment(conn, enrichment)


def test_get_complaint_reads_it_from_the_database(conn):
    save_complaint_waiting_for_review(conn)

    complaint = call_tool("get_complaint", {"complaint_id": "8123456"})

    assert (complaint["narrative"], complaint["status"]) == (NARRATIVE, "needs_review")
    assert complaint["result"]["issue"] == "Fees or interest"
    assert complaint["enrichment"]["urgency"] == "high"
    assert "true_product" not in complaint


def test_list_complaints_filters_in_the_database(conn):
    save_complaint_waiting_for_review(conn, "1")
    save_complaint_waiting_for_review(conn, "2")

    waiting = call_tool("list_complaints", {"show": "waiting"})
    high = call_tool("list_complaints", {"show": "high", "limit": 1})

    assert waiting["total"] == 2
    assert {item["complaint_id"] for item in waiting["items"]} == {"1", "2"}
    assert (len(high["items"]), high["total"]) == (1, 2)


def test_the_review_queue_and_stats_count_the_waiting_complaint(conn):
    save_complaint_waiting_for_review(conn)

    queue = call_tool("get_review_queue")
    stats = call_tool("get_pipeline_stats")

    assert [item["complaint_id"] for item in queue["items"]] == ["8123456"]
    assert (stats["complaints"], stats["needs_review"]) == (1, 1)
