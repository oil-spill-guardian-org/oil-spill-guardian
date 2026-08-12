"""Tests for the CDSE->GIBS imagery freshness resolver and its API router.

The resolver is exercised with injected fake clients (offline); the router is
exercised by monkeypatching the resolver so no network is ever touched.
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.services import imagery_resolver as svc

WHEN = datetime(2024, 1, 15, 12, 0, tzinfo=UTC)
BBOX = (68.0, 17.0, 76.0, 23.0)  # west, south, east, north


class FakeScene:
    def __init__(self, acquisition: datetime):
        self.acquisition_time = acquisition

    def to_dict(self) -> dict:
        return {
            "id": "FAKE-SCENE",
            "title": "fake",
            "acquisition_time": self.acquisition_time.isoformat(),
            "footprint": {"type": "Polygon"},
        }


class FakeSentinel:
    def __init__(self, scene):
        self.scene = scene
        self.error = False
        self.calls = 0

    def search_scene(self, lat, lon, when, lookback_hours=None):
        self.calls += 1
        if self.error:
            raise RuntimeError("CDSE down")
        return self.scene


class FakeGibs:
    def __init__(self, result):
        self.result = result
        self.error = False
        self.calls = 0

    def latest_imagery(self, bbox, when=None):
        self.calls += 1
        if self.error:
            raise RuntimeError("GIBS down")
        return self.result


def gibs_payload():
    return {
        "source": "gibs",
        "provider": "EOSDIS / NASA GIBS",
        "layer": "MODIS_Terra_CorrectedReflectance_TrueColor",
        "date": "2024-01-14",
        "freshness_hours": 12.0,
        "bbox": list(BBOX),
        "image_urls": ["http://example/tile.jpg"],
        "best": "http://example/tile.jpg",
    }


# -- resolver -----------------------------------------------------------------
def test_resolver_returns_cdse_when_scene_fresh():
    sentinel = FakeSentinel(FakeScene(WHEN - timedelta(hours=10)))
    gibs = FakeGibs(gibs_payload())
    result = svc.resolve_current_imagery(WHEN, bbox=BBOX, sentinel_client=sentinel, gibs_client=gibs)
    assert result["source"] == "cdse"
    assert result["available"] is True
    assert result["scene"]["id"] == "FAKE-SCENE"
    assert gibs.calls == 0  # must not fall to GIBS


def test_resolver_falls_back_to_gibs_when_scene_too_old():
    sentinel = FakeSentinel(FakeScene(WHEN - timedelta(hours=200)))
    gibs = FakeGibs(gibs_payload())
    result = svc.resolve_current_imagery(WHEN, bbox=BBOX, sentinel_client=sentinel, gibs_client=gibs)
    assert result["source"] == "gibs"
    assert result["available"] is True
    assert result["layer"] == "MODIS_Terra_CorrectedReflectance_TrueColor"


def test_resolver_falls_back_to_gibs_when_no_scene():
    gibs = FakeGibs(gibs_payload())
    result = svc.resolve_current_imagery(WHEN, bbox=BBOX, sentinel_client=FakeSentinel(None), gibs_client=gibs)
    assert result["source"] == "gibs"


def test_resolver_uses_gibs_when_cdse_errors():
    sentinel = FakeSentinel(None)
    sentinel.error = True
    result = svc.resolve_current_imagery(WHEN, bbox=BBOX, sentinel_client=sentinel, gibs_client=FakeGibs(gibs_payload()))
    assert result["source"] == "gibs"


def test_resolver_none_when_everything_unavailable():
    result = svc.resolve_current_imagery(
        WHEN, bbox=BBOX, sentinel_client=FakeSentinel(None), gibs_client=FakeGibs(None)
    )
    assert result["source"] == "none"
    assert result["available"] is False


def test_resolver_none_when_gibs_errors_after_no_scene():
    gibs = FakeGibs(None)
    gibs.error = True  # simulates the GIBS availability check itself failing
    result = svc.resolve_current_imagery(WHEN, bbox=BBOX, sentinel_client=FakeSentinel(None), gibs_client=gibs)
    assert result["source"] == "none"
    assert result["available"] is False


# -- router -------------------------------------------------------------------
def _auth() -> dict[str, str]:
    from conftest import auth_headers

    return auth_headers()


def _patch_resolver(monkeypatch, payload):
    monkeypatch.setattr(svc, "resolve_current_imagery", lambda *a, **k: payload)
    monkeypatch.setattr(svc, "gibs_latest", lambda *a, **k: payload)


def test_current_route_returns_payload(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import imagery

    monkeypatch.setattr(imagery, "resolve_current_imagery", lambda *a, **k: gibs_payload())
    app = FastAPI()
    app.include_router(imagery.router)
    resp = TestClient(app).get("/api/imagery/current", headers=_auth())
    assert resp.status_code == 200
    assert resp.json()["source"] == "gibs"


def test_current_route_rejects_bad_bbox(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import imagery

    app = FastAPI()
    app.include_router(imagery.router)
    resp = TestClient(app).get("/api/imagery/current?bbox=1,2,3", headers=_auth())
    assert resp.status_code == 400


def test_latest_route(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import imagery

    monkeypatch.setattr(imagery, "gibs_latest", lambda *a, **k: gibs_payload())
    app = FastAPI()
    app.include_router(imagery.router)
    resp = TestClient(app).get("/api/imagery/latest", headers=_auth())
    assert resp.status_code == 200
    assert resp.json()["source"] == "gibs"