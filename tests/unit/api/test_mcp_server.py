"""Unit tests for the MCP server's tools, called through an in-memory MCP client."""

from __future__ import annotations

import asyncio

import psycopg
import pytest
from mcp import Client

from api import mcp_server, responses
from pipeline.config import Settings
from pipeline.db import ComplaintView

from factories import make_enrichment, make_result, stored_complaint

STATS = {
    "complaints": 1000,
    "classified": 998,
    "needs_review": 74,
    "reviewed": 3,
    "enriched": 808,
    "llm_calls_today": 500,
    "llm_cost_today_usd": 0.036,
    "llm_cost_total_usd": 0.058,
    "median_classification_ms": 231.0,
    "median_enrichment_ms": None,
}


class FakeConnection:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


@pytest.fixture
def connections(monkeypatch):
    """The connections tool calls open: fakes, so no test reaches Postgres."""

    opened = []

    def connect(settings):
        opened.append(FakeConnection())
        return opened[-1]

    monkeypatch.setattr(mcp_server, "connect", connect)

    return opened


@pytest.fixture
def fake(make_app, connections):
    """The API's fake data, which the tools read through their fake connections."""

    app = make_app()
    app.stats = STATS

    return app


def call_tool(name: str, arguments: dict | None = None):
    """Call a tool the way an AI assistant would, through an MCP client."""

    async def scenario():
        async with Client(mcp_server.server) as client:
            return await client.call_tool(name, arguments or {})

    return asyncio.run(scenario())


def list_tools():
    async def scenario():
        async with Client(mcp_server.server) as client:
            return (await client.list_tools()).tools

    return asyncio.run(scenario())


def test_every_tool_is_marked_read_only():
    tools = list_tools()

    assert tools
    assert all(tool.annotations.read_only_hint for tool in tools)


def test_pipeline_stats_include_the_daily_llm_cap(fake, monkeypatch):
    monkeypatch.setattr(responses, "get_settings", lambda: Settings(_env_file=None, llm_daily_cap=500))

    result = call_tool("get_pipeline_stats")

    assert not result.is_error
    assert result.structured_content["needs_review"] == 74
    assert result.structured_content["llm_daily_cap"] == 500
    assert result.structured_content["median_enrichment_ms"] is None


def test_each_call_closes_its_connection_even_when_it_fails(fake, connections):
    call_tool("get_pipeline_stats")
    call_tool("get_complaint", {"complaint_id": "unknown"})

    assert len(connections) == 2
    assert all(conn.closed for conn in connections)


def test_an_unavailable_database_is_reported_to_the_model(make_app, monkeypatch):
    make_app()

    def refuse(settings):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(mcp_server, "connect", refuse)

    result = call_tool("get_pipeline_stats")

    assert result.is_error
    assert "database is unavailable" in result.content[0].text


def test_model_evaluation_marks_the_classifier_as_in_use():
    result = call_tool("get_model_evaluation")

    in_use = [entry for entry in result.structured_content["approaches"] if entry["in_use"]]
    assert [entry["approach"] for entry in in_use] == ["classifier"]
    assert result.structured_content["product_confusion"]["labels"]


def test_get_complaint_returns_it_with_its_result_and_summary(fake):
    fake.complaints["8123456"] = stored_complaint()
    fake.results["8123456"] = make_result("needs_review")
    fake.enrichments["8123456"] = make_enrichment()

    result = call_tool("get_complaint", {"complaint_id": "8123456"})
    complaint = result.structured_content

    assert not result.is_error
    assert complaint["status"] == "needs_review"
    assert (complaint["result"]["product"], complaint["result"]["confidence"]) == ("Credit card", 0.21)
    assert complaint["enrichment"]["urgency"] == "medium"


def test_get_complaint_never_returns_internal_fields(fake):
    fake.complaints["8123456"] = stored_complaint()
    fake.enrichments["8123456"] = make_enrichment()

    complaint = call_tool("get_complaint", {"complaint_id": "8123456"}).structured_content

    assert "true_product" not in complaint and "true_issue" not in complaint
    assert "cost_usd" not in complaint["enrichment"]


def test_an_unknown_complaint_is_reported_to_the_model(fake):
    result = call_tool("get_complaint", {"complaint_id": "unknown"})

    assert result.is_error
    assert "No complaint has the ID unknown" in result.content[0].text


def test_list_complaints_pages_through_with_a_filter(fake):
    fake.recent = [ComplaintView(stored_complaint(str(n)), None, None) for n in range(15)]

    page = call_tool("list_complaints", {"show": "waiting", "limit": 5, "offset": 10}).structured_content

    assert [item["complaint_id"] for item in page["items"]] == ["10", "11", "12", "13", "14"]
    assert page["total"] == 15
    assert fake.recent_queries == [(5, 10, "waiting", None)]


def test_list_complaints_defaults_to_the_10_most_recent(fake):
    call_tool("list_complaints")

    assert fake.recent_queries == [(10, 0, "all", None)]


@pytest.mark.parametrize(
    "arguments", [{"limit": 0}, {"limit": 51}, {"offset": -1}, {"show": "everything"}]
)
def test_list_complaints_rejects_arguments_out_of_range(fake, arguments):
    result = call_tool("list_complaints", arguments)

    assert result.is_error
    assert fake.recent_queries == []


def test_review_queue_comes_a_page_at_a_time_with_the_total(fake):
    fake.queue = [ComplaintView(stored_complaint(str(n)), make_result("needs_review"), None) for n in range(5)]

    page = call_tool("get_review_queue", {"limit": 2, "offset": 2}).structured_content

    assert [item["complaint_id"] for item in page["items"]] == ["2", "3"]
    assert page["items"][0]["result"]["confidence"] == 0.21
    assert page["total"] == 5


def test_an_empty_review_queue_is_not_an_error(fake):
    result = call_tool("get_review_queue")

    assert not result.is_error
    assert result.structured_content == {"items": [], "total": 0}


@pytest.mark.parametrize("arguments", [{"limit": 0}, {"limit": 21}, {"offset": -1}])
def test_review_queue_rejects_arguments_out_of_range(fake, arguments):
    assert call_tool("get_review_queue", arguments).is_error
