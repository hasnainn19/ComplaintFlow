"""POST /auth/demo-login: swap the review demo password for a reviewer token."""

from __future__ import annotations

import hmac
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from api.auth import create_token
from api.rate_limit import RateLimiter, enforce
from pipeline.config import get_settings

router = APIRouter()

# Slows down anyone guessing the password
LOGIN_ATTEMPTS = 5
LOGIN_WINDOW_SECONDS = 15 * 60
login_limiter = RateLimiter(LOGIN_ATTEMPTS, LOGIN_WINDOW_SECONDS)


def get_login_limiter() -> RateLimiter:
    """Endpoints ask for the limiter through this, so tests can start each with a fresh one."""

    return login_limiter


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str


class LoginOut(BaseModel):
    token: str
    expires_at: datetime


@router.post(
    "/auth/demo-login",
    response_model=LoginOut,
    responses={
        401: {"description": "Wrong password"},
        429: {"description": "Too many attempts; wait for Retry-After seconds"},
        503: {"description": "No review password is set on the server"},
    },
)
def demo_login(
    body: LoginIn, request: Request, limiter: RateLimiter = Depends(get_login_limiter)
) -> LoginOut:
    """Check the review demo password and return a token for the review actions, valid for 8 hours.

    Send the token as "Authorization: Bearer <token>".
    """

    password = get_settings().review_demo_password
    if password is None:
        raise HTTPException(status_code=503, detail="Review sign-in is not set up on this server")

    # Every attempt counts, right or wrong
    enforce(limiter, request, "Too many sign-in attempts, please try again later")

    # Takes the same time however much of the password matches, so timing gives nothing away
    if not hmac.compare_digest(body.password.encode(), password.get_secret_value().encode()):
        raise HTTPException(status_code=401, detail="Wrong password")

    token, expires_at = create_token()

    return LoginOut(token=token, expires_at=expires_at)
