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


# -- hybrid resolver ---------------------------------------------------------
class FakeEumetsat:
    def __init__(self, result):
        self.result = result
        self.error = False
        self.calls = 0

    def latest_conditions(self, bbox, when=None):
        self.calls += 1
        if self.error:
            raise RuntimeError("EUMETSAT down")
        return self.result


def eumetsat_payload():
    return {
        "source": "eumetsat",
        "provider": "EUMETSAT Data Store",
        "collection": "EO:EUMETSAT:MET:OCEAN:INDIAN_OCEAN:15MIN:2KM",
        "item_id": "eum-001",
        "date": "2024-01-15",
        "publication_date": "2024-01-15T10:00:00Z",
        "freshness_hours": 2.0,
        "bbox": list(BBOX),
        "center": {"lat": 20.0, "lon": 72.0},
        "image_url": "https://example.eumetsat/image.tiff",
        "content_type": "image/tiff",
    }


def _hybrid(scene, gibs=None, eumetsat=None, when=WHEN):
    return svc.resolve_hybrid_imagery(
        when,
        bbox=BBOX,
        sentinel_client=FakeSentinel(scene),
        gibs_client=FakeGibs(gibs_payload() if gibs is None else gibs),
        eumetsat_client=FakeEumetsat(eumetsat_payload() if eumetsat is None else eumetsat),
    )


def test_hybrid_three_layers_when_sar_fresh():
    # 10h-old SAR pass is within the 24h SAR window -> SAR + NASA + geostationary.
    result = _hybrid(scene=FakeScene(WHEN - timedelta(hours=10)))
    assert result["available"] is True
    assert result["sar_primary_available"] is True
    assert [im["role"] for im in result["images"]] == [
        "sar_primary",
        "optical_context",
        "conditions_backdrop",
    ]
    sar = result["images"][0]
    assert sar["source"] == "cdse"
    assert sar["age_hours"] == 10.0
    gibs = result["images"][1]
    assert gibs["source"] == "gibs"
    assert gibs["age_hours"] == 12.0
    assert result["images"][2]["source"] == "eumetsat"
    # every image normalized to acquisition_time + age_hours
    for im in result["images"]:
        assert im.get("acquisition_time") is not None
        assert im.get("age_hours") is not None


def test_hybrid_falls_back_to_nasa_plus_geostationary_when_sar_stale():
    # 200h-old SAR pass is outside the 24h window -> no SAR layer.
    result = _hybrid(scene=FakeScene(WHEN - timedelta(hours=200)))
    assert result["available"] is True
    assert result["sar_primary_available"] is False
    roles = [im["role"] for im in result["images"]]
    assert "sar_primary" not in roles
    assert "optical_context" in roles  # NASA VIIRS/MODIS browse fallback
    assert "conditions_backdrop" in roles  # geostationary always-on


def test_hybrid_no_sar_when_cdse_returns_none():
    result = _hybrid(scene=None)
    assert result["sar_primary_available"] is False
    assert all(im["role"] != "sar_primary" for im in result["images"])
    assert any(im["role"] == "optical_context" for im in result["images"])
    assert any(im["role"] == "conditions_backdrop" for im in result["images"])


def test_hybrid_never_500_when_sar_errors():
    sentinel = FakeSentinel(None)
    sentinel.error = True  # search_scene raises
    result = svc.resolve_hybrid_imagery(
        WHEN,
        bbox=BBOX,
        sentinel_client=sentinel,
        gibs_client=FakeGibs(gibs_payload()),
        eumetsat_client=FakeEumetsat(eumetsat_payload()),
    )
    assert result["sar_primary_available"] is False
    roles = [im["role"] for im in result["images"]]
    assert "optical_context" in roles  # NASA still present despite SAR failure
    assert "conditions_backdrop" in roles
    assert result["available"] is True


def test_hybrid_none_when_everything_unavailable():
    result = svc.resolve_hybrid_imagery(
        WHEN,
        bbox=BBOX,
        sentinel_client=FakeSentinel(None),
        gibs_client=FakeGibs(None),
        eumetsat_client=FakeEumetsat(None),
    )
    assert result["available"] is False
    assert result["images"] == []
    assert result["sar_primary_available"] is False
    assert result["image_count"] == 0


def test_hybrid_includes_geostationary_when_optical_absent():
    # GIBS returns None (no browse tile) but the EUMETSAT backdrop still present.
    result = svc.resolve_hybrid_imagery(
        WHEN,
        bbox=BBOX,
        sentinel_client=FakeSentinel(None),
        gibs_client=FakeGibs(None),
        eumetsat_client=FakeEumetsat(eumetsat_payload()),
    )
    assert result["available"] is True
    roles = [im["role"] for im in result["images"]]
    assert "conditions_backdrop" in roles
    assert "optical_context" not in roles


def test_hybrid_route_returns_image_list(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import imagery

    fake = {
        "available": True,
        "bbox": [68.0, 17.0, 76.0, 23.0],
        "center": {"lat": 20.0, "lon": 72.0},
        "sar_recent_window_hours": 24.0,
        "sar_primary_available": False,
        "image_count": 2,
        "images": [
            {
                "role": "optical_context",
                "source": "gibs",
                "acquisition_time": "2024-01-14T12:00:00Z",
                "age_hours": 12.0,
            },
            {
                "role": "conditions_backdrop",
                "source": "eumetsat",
                "acquisition_time": "2024-01-15T10:00:00Z",
                "age_hours": 2.0,
            },
        ],
    }
    monkeypatch.setattr(imagery, "resolve_hybrid_imagery", lambda *a, **k: fake)
    app = FastAPI()
    app.include_router(imagery.router)
    resp = TestClient(app).get("/api/imagery/hybrid")
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body["images"], list)
    assert body["sar_primary_available"] is False
    assert body["images"][0]["role"] == "optical_context"