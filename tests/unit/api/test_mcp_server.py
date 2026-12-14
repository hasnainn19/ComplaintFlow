"""Unit tests for the MCP server's tools, called through an in-memory MCP client."""

from __future__ import annotations

import asyncio

import psycopg
import pytest
from mcp import Client

from api import mcp_server, responses
from pipeline.config import Settings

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
def connections(make_app, monkeypatch):
    """The API's fake data, with each tool call opening a fake connection instead of one to Postgres."""

    app = make_app()
    app.stats = STATS
    opened = []

    def connect(settings):
        opened.append(FakeConnection())
        return opened[-1]

    monkeypatch.setattr(mcp_server, "connect", connect)

    return opened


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


def test_pipeline_stats_include_the_daily_llm_cap(connections, monkeypatch):
    monkeypatch.setattr(responses, "get_settings", lambda: Settings(_env_file=None, llm_daily_cap=500))

    result = call_tool("get_pipeline_stats")

    assert not result.is_error
    assert result.structured_content["needs_review"] == 74
    assert result.structured_content["llm_daily_cap"] == 500
    assert result.structured_content["median_enrichment_ms"] is None


def test_each_call_closes_its_connection(connections):
    call_tool("get_pipeline_stats")
    call_tool("get_pipeline_stats")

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
