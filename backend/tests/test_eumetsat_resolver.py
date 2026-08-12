"""Tests for the EUMETSAT conditions resolver and its API router.

The resolver is exercised with injected fake clients (offline); the router is
exercised by monkeypatching the resolver so no network is ever touched.
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.services import eumetsat_resolver as svc

WHEN = datetime(2024, 1, 15, 12, 0, tzinfo=UTC)
BBOX = (40.0, -40.0, 120.0, 30.0)


class FakeClient:
    def __init__(self, result):
        self.result = result
        self.error = False
        self.calls = 0

    def latest_conditions(self, bbox, when=None):
        self.calls += 1
        if self.error:
            raise RuntimeError("EUMETSAT down")
        return self.result


# -- resolver ----------------------------------------------------------------
def test_resolver_returns_eumetsat_when_available():
    fake = FakeClient({
        "source": "eumetsat",
        "image_url": "http://example/tile.jpg",
        "freshness_hours": 1.0,
    })
    result = svc.resolve_eumetsat_conditions(WHEN, bbox=BBOX, eumetsat_client=fake)
    assert result["source"] == "eumetsat"
    assert result["available"] is True
    assert result["image_url"] == "http://example/tile.jpg"
    assert fake.calls == 1


def test_resolver_returns_unavailable_when_none():
    fake = FakeClient(None)
    result = svc.resolve_eumetsat_conditions(WHEN, bbox=BBOX, eumetsat_client=fake)
    assert result["source"] == "eumetsat"
    assert result["available"] is False


def test_resolver_returns_unavailable_when_client_errors():
    fake = FakeClient(None)
    fake.error = True
    result = svc.resolve_eumetsat_conditions(WHEN, bbox=BBOX, eumetsat_client=fake)
    assert result["available"] is False


def test_resolver_uses_default_bbox():
    fake = FakeClient({
        "source": "eumetsat",
        "image_url": "http://example/tile.jpg",
    })
    result = svc.resolve_eumetsat_conditions(WHEN, eumetsat_client=fake)
    assert result["bbox"] == list(svc.default_bbox())


# -- router -------------------------------------------------------------------
def _patch_resolver(monkeypatch, payload):
    monkeypatch.setattr(svc, "resolve_eumetsat_conditions", lambda *a, **k: payload)


def _auth() -> dict[str, str]:
    from conftest import auth_headers

    return auth_headers()


def test_conditions_route_returns_payload(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import eumetsat

    _patch_resolver(monkeypatch, {
        "source": "eumetsat",
        "available": True,
        "image_url": "http://example/tile.jpg",
    })
    app = FastAPI()
    app.include_router(eumetsat.router)
    resp = TestClient(app).get("/api/eumetsat/conditions", headers=_auth())
    assert resp.status_code == 200
    assert resp.json()["source"] == "eumetsat"


def test_conditions_route_rejects_bad_bbox(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import eumetsat

    app = FastAPI()
    app.include_router(eumetsat.router)
    resp = TestClient(app).get("/api/eumetsat/conditions?bbox=1,2,3", headers=_auth())
    assert resp.status_code == 400
