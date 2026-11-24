"""Unit tests for GET /health."""

from __future__ import annotations

import pytest


def test_health_is_ok_when_everything_is_up(make_app):
    response = make_app().client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"postgres": "ok", "kafka": "ok"}


@pytest.mark.parametrize(
    ("postgres_up", "kafka_up", "expected"),
    [
        (False, True, {"postgres": "unavailable", "kafka": "ok"}),
        (True, False, {"postgres": "ok", "kafka": "unavailable"}),
        (False, False, {"postgres": "unavailable", "kafka": "unavailable"}),
    ],
)
def test_health_reports_what_is_down(make_app, postgres_up, kafka_up, expected):
    response = make_app(postgres_up, kafka_up).client.get("/health")

    assert response.status_code == 503
    assert response.json() == expected

