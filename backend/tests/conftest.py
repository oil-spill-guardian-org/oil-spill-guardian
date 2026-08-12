"""Shared test setup for backend tests.

Sets a deterministic JWT secret so router tests can mint valid tokens, and
puts the backend + repo root on ``sys.path`` early so every module imports
identically regardless of the working directory.
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.core import security

security.settings.jwt_secret_key = "test-secret-key-0123456789abcdef0123456789abcdef"


def auth_headers() -> dict[str, str]:
    """Bearer token headers for Phase 5 API router tests."""
    return {"Authorization": f"Bearer {security.create_token('operator')}"}