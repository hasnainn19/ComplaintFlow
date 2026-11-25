"""Unit tests for how the app is set up: which sites may call it, and what its schema describes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api import main
from pipeline.config import get_settings


def preflight(client: TestClient, origin: str):
    """The OPTIONS request a browser sends before a cross-origin POST with a JSON body."""

    return client.options(
        "/complaints",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )


def test_the_demo_site_may_call_the_api(make_app):
    allowed = get_settings().cors_origins[0]

    response = preflight(make_app().client, allowed)

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == allowed


def test_other_sites_may_not_call_the_api(make_app):
    response = preflight(make_app().client, "https://somewhere-else.example")

    assert "access-control-allow-origin" not in response.headers



def test_the_schema_describes_each_live_event():
    schemas = main.app.openapi()["components"]["schemas"]

    assert {"ReceivedOut", "ClassificationOut", "EnrichedOut"} <= schemas.keys()
    assert schemas["ClassificationOut"]["properties"]["result"] == {"$ref": "#/components/schemas/ResultOut"}
