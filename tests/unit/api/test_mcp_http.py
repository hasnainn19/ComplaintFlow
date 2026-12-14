"""Unit tests for serving the MCP server at /mcp in the API, with Kafka and Postgres replaced by fakes."""

from __future__ import annotations

from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from api import main, mcp_server, responses
from pipeline.config import Settings

HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

TOOLS = {"get_complaint", "list_complaints", "get_review_queue", "get_pipeline_stats", "get_model_evaluation"}


class FakeRelay:
    def __init__(self, hub):
        pass

    def start(self):
        pass

    def stop(self):
        pass


@pytest.fixture(scope="module")
def client():
    """The API, started once for the module like a real server: the MCP session manager can only start once."""

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(main, "make_producer", Mock)
        monkeypatch.setattr(main, "EventRelay", FakeRelay)
        monkeypatch.setattr(mcp_server, "connect", lambda settings: Mock())
        monkeypatch.setattr(responses, "review_queue", lambda conn, limit, offset: [])
        monkeypatch.setattr(responses, "review_queue_size", lambda conn: 0)

        with TestClient(main.app, base_url="http://localhost:8000") as client:
            yield client


def rpc(client: TestClient, method: str, params: dict | None = None, host: str | None = None):
    """Send one JSON-RPC request to /mcp, as a remote MCP client does."""

    headers = HEADERS if host is None else {**HEADERS, "Host": host}
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}

    return client.post("/mcp", json=body, headers=headers, follow_redirects=False)


def test_mcp_answers_at_its_path_without_a_redirect(client):
    response = rpc(client, "tools/list")

    assert response.status_code == 200
    assert {tool["name"] for tool in response.json()["result"]["tools"]} == TOOLS


def test_tools_can_be_called_over_http(client):
    response = rpc(client, "tools/call", {"name": "get_review_queue", "arguments": {}})

    assert response.json()["result"]["structuredContent"] == {"items": [], "total": 0}


def test_requests_for_another_host_are_refused(client):
    assert rpc(client, "tools/list", host="somewhere-else.example").status_code == 421


def test_requests_for_the_configured_api_hostname_are_answered(monkeypatch):
    settings = Settings(_env_file=None, api_hostname="api.complaintflow.example")
    monkeypatch.setattr(mcp_server, "get_settings", lambda: settings)

    with TestClient(mcp_server.http_app(), base_url="http://localhost:8000") as client:
        response = rpc(client, "tools/list", host="api.complaintflow.example")

    assert response.status_code == 200


def test_the_rest_api_is_unchanged(client):
    assert "/mcp" not in main.app.openapi()["paths"]
    assert client.get("/no-such-path").json() == {"detail": "Not Found"}
