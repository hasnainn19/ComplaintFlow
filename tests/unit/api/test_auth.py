"""Unit tests for the review demo sign-in and the reviewer token check."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from api import auth
from api.routes import auth as auth_routes
from pipeline.config import Settings

PASSWORD = "correct horse battery staple"


@pytest.fixture
def client(make_app, monkeypatch):
    """A test client for an API whose review password is set."""

    settings = Settings(_env_file=None, review_demo_password=PASSWORD)
    monkeypatch.setattr(auth_routes, "get_settings", lambda: settings)

    return make_app().client


def login(client: TestClient, password: str = PASSWORD):
    return client.post("/auth/demo-login", json={"password": password})


def test_the_right_password_returns_a_token_valid_for_8_hours(client):
    response = login(client)

    assert response.status_code == 200
    body = response.json()
    assert auth.is_valid_token(body["token"])

    expires_at = datetime.fromisoformat(body["expires_at"])
    assert timedelta(hours=7, minutes=59) < expires_at - datetime.now(timezone.utc) <= timedelta(hours=8)


def test_a_wrong_password_returns_401(client):
    response = login(client, "guess")

    assert response.status_code == 401
    assert "token" not in response.json()


def test_sign_in_is_refused_when_no_password_is_set(make_app, monkeypatch):
    monkeypatch.setattr(auth_routes, "get_settings", lambda: Settings(_env_file=None, review_demo_password=None))

    assert login(make_app().client).status_code == 503


def test_too_many_attempts_return_429_even_with_the_right_password(client):
    for _ in range(auth_routes.LOGIN_ATTEMPTS):
        login(client, "guess")

    response = login(client)

    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


@pytest.fixture
def protected():
    """A client for a small app with one route that needs a reviewer token."""

    app = FastAPI()

    @app.get("/protected", dependencies=[Depends(auth.require_reviewer)])
    def protected_route():
        return {"ok": True}

    return TestClient(app)


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_a_valid_token_is_let_through(protected):
    token, _ = auth.create_token()

    assert protected.get("/protected", headers=bearer(token)).status_code == 200


def test_a_request_without_a_token_returns_401(protected):
    response = protected.get("/protected")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "token",
    [
        "not-a-token",
        auth.create_token(now=datetime.now(timezone.utc) - timedelta(hours=9))[0],  # expired
        jwt.encode({"sub": "reviewer"}, secrets.token_urlsafe(32), algorithm="HS256"),  # signed elsewhere
        jwt.encode({"sub": "someone"}, auth.SIGNING_KEY, algorithm="HS256"),  # not for a reviewer
        jwt.encode({"sub": "reviewer"}, auth.SIGNING_KEY, algorithm="HS256"),  # never expires
    ],
)
def test_an_invalid_token_returns_401(protected, token):
    assert protected.get("/protected", headers=bearer(token)).status_code == 401
