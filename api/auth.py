"""Signed tokens for the review demo: issued after the password check, required by review actions."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

TOKEN_LIFETIME = timedelta(hours=8)
ALGORITHM = "HS256"
SUBJECT = "reviewer"

# A new key each time the API starts, so restarting it signs every reviewer out.
# The demo has one API process, so no key needs to be shared or stored.
SIGNING_KEY = secrets.token_urlsafe(32)

# auto_error=False so a missing header gets the same 401 as a bad token
bearer = HTTPBearer(auto_error=False)


def create_token(now: datetime | None = None) -> tuple[str, datetime]:
    """A reviewer token and when it expires."""

    now = now or datetime.now(timezone.utc)
    expires_at = now + TOKEN_LIFETIME

    token = jwt.encode({"sub": SUBJECT, "iat": now, "exp": expires_at}, SIGNING_KEY, algorithm=ALGORITHM)

    return token, expires_at


def is_valid_token(token: str) -> bool:
    """True if the token was signed by this API, has not expired and is for a reviewer."""

    try:
        claims = jwt.decode(token, SIGNING_KEY, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.InvalidTokenError:
        return False

    return claims.get("sub") == SUBJECT


def require_reviewer(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    """Reject the request with 401 unless it carries a valid reviewer token."""

    if credentials is None or not is_valid_token(credentials.credentials):
        raise HTTPException(
            status_code=401,
            detail="Sign in to review complaints",
            headers={"WWW-Authenticate": "Bearer"},
        )
