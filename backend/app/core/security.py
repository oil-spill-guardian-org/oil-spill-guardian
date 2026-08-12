"""JWT auth for Task 5.1: token issue/validation + ``require_operator`` guard.

The WebSocket router (``routers/ws.py``) used to own JWT logic; it now imports
the shared helpers from here so every surface validates the same token with the
same secret.
"""
from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..config import settings

_bearer = HTTPBearer(auto_error=False)


def jwt_secret() -> str:
    """Signing secret: ``JWT_SECRET_KEY`` env (live), else settings/.env,
    else ``SECRET_KEY`` env. Mirrors the original ``/ws/live`` lookup."""
    return (
        os.getenv("JWT_SECRET_KEY")
        or settings.jwt_secret_key
        or os.getenv("SECRET_KEY")
        or ""
    )


def jwt_algorithm() -> str:
    return settings.jwt_algorithm


def create_token(subject: str, *, ttl_hours: int = 12) -> str:
    secret = jwt_secret()
    if not secret:
        raise RuntimeError("JWT secret is not configured (set JWT_SECRET_KEY)")
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "iat": now,
        "exp": now + timedelta(hours=ttl_hours),
    }
    return jwt.encode(payload, secret, algorithm=jwt_algorithm())


def decode_token(token: str) -> dict:
    """Decode/validate a JWT. Raises ``ValueError`` (no secret) or
    ``jwt.InvalidTokenError`` (missing/bad/expired token)."""
    secret = jwt_secret()
    if not secret:
        raise ValueError("JWT secret is not configured")
    return jwt.decode(token, secret, algorithms=[jwt_algorithm()])


def verify_operator_credentials(username: str, password: str) -> bool:
    """Check login creds against the configured demo operator."""
    return (
        username == settings.operator_username
        and password == settings.operator_password
    )


# Backward-compatible name used by the WebSocket router / probes.
validate_token = decode_token


def require_operator(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """FastAPI dependency: 401 unless a valid bearer token is supplied."""
    if creds is None or not creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        decode_token(creds.credentials)
    except (jwt.InvalidTokenError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None