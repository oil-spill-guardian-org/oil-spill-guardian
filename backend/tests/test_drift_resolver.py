"""Tests for the oil-drift resolver and its API router (Task 3.8).

Fully offline: both the Open-Meteo and CMEMS clients are injected as fakes that
return deterministic hourly grids, so no network is ever touched. The router is
exercised by monkeypatching the resolver (as in ``test_imagery_resolver``).
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.services import drift_resolver as svc  # noqa: E402

WHEN = datetime(2024, 1, 15, 12, 0, tzinfo=timezone.utc)
ORIGIN = (20.0, 72.0)


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def wind_payload(u=-10.0, v=0.0, speed=10.0):
    """Open-Meteo-style payload: steady wind -> u/v in m/s each hour."""
    return {
        "hourly": [
            {
                "time": _iso(WHEN + timedelta(hours=i)),
                "wind_speed_ms": speed,
                "wind_direction_deg": 90.0,
                "wind_u_ms": u,
                "wind_v_ms": v,
                "wind_gusts_ms": speed + 2,
                "wind_speed_knots": speed * 1.94384,
            }
            for i in range(4)
        ]
    }


def currents_payload(u=0.5, v=0.5):
    return {
        "hourly": [
            {"time": _iso(WHEN + timedelta(hours=i)), "uo": u, "vo": v, "thetao": 29.0}
            for i in range(4)
        ]
    }


def marine_payload():
    return {
        "hourly": [
            {
                "time": _iso(WHEN + timedelta(hours=i)),
                "wave_height_m": 1.5,
                "wave_direction_deg": 250.0,
                "sea_surface_temperature_c": 29.2,
            }
            for i in range(4)
        ]
    }


class FakeOpenMeteo:
    def __init__(self, wind_result, marine_result=None, wind_error=False):
        self.wind_result = wind_result
        self.marine_result = marine_result
        self.wind_error = wind_error

    def wind(self, lat, lon, *, when=None, hours=24, variables=None):
        if self.wind_error:
            raise RuntimeError("Open-Meteo down")
        return self.wind_result

    def marine(self, lat, lon, *, when=None, hours=24, variables=None):
        return self.marine_result


class FakeCmems:
    def __init__(self, api_key, currents=None, waves=None):
        self.api_key = api_key
        self.currents_result = currents
        self.waves_result = waves

    def currents(self, lat, lon, *, when=None, hours=24):
        return self.currents_result

    def waves(self, lat, lon, *, when=None, hours=24):
        return self.waves_result


def om(wind=None, marine=None, wind_error=False):
    return FakeOpenMeteo(wind_payload() if wind is None else wind, marine_result=marine, wind_error=wind_error)


def cmems(api_key="", currents=None, waves=None):
    return FakeCmems(api_key, currents=currents, waves=waves)

# -- resolver: wind-only (CMEMS unkeyed) ------------------------------------
def test_resolver_wind_only_available():
    result = svc.resolve_drift_prediction(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        openmeteo_client=om(marine=marine_payload()), cmems_client=cmems(),
    )
    assert result["available"] is True
    assert result["sources"]["wind"] == "open-meteo"
    assert result["sources"]["currents"] == "none"
    assert result["sources"]["waves"] in ("open-meteo", "none")
    assert result["summary"]["dominant_driver"] == "wind"
    assert len(result["trajectory"]) == 4  # 3 hours + final


def test_resolver_origin_starts_at_spill_point():
    result = svc.resolve_drift_prediction(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        openmeteo_client=om(), cmems_client=cmems(),
    )
    assert result["trajectory"][0]["lat"] == round(ORIGIN[0], 5)
    assert result["trajectory"][0]["lon"] == round(ORIGIN[1], 5)


def test_resolver_uses_default_origin_when_unspecified():
    result = svc.resolve_drift_prediction(
        when=WHEN, hours=3, openmeteo_client=om(), cmems_client=cmems()
    )
    assert result["available"] is True
    want = {"lat": round(svc.default_origin()[0], 5), "lon": round(svc.default_origin()[1], 5)}
    assert result["origin"] == want


# -- resolver: CMEMS currents enhanced --------------------------------------
def test_resolver_uses_cmems_currents_when_keyed():
    result = svc.resolve_drift_prediction(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        openmeteo_client=om(),
        cmems_client=cmems(api_key="k", currents=currents_payload(2.0, 2.0)),
    )
    assert result["available"] is True
    assert result["sources"]["currents"] == "cmems"
    assert result["summary"]["dominant_driver"] == "cmems-currents"
    # Strong northward current -> the parcel must move north from the origin.
    assert result["trajectory"][1]["lat"] > result["trajectory"][0]["lat"]


def test_resolver_wind_when_currents_missing_but_keyed():
    result = svc.resolve_drift_prediction(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=1,
        openmeteo_client=om(), cmems_client=cmems(api_key="k", currents=None),
    )
    assert result["sources"]["currents"] == "none"
    assert result["available"] is True


# -- graceful failure --------------------------------------------------------
def test_resolver_available_false_when_wind_unavailable():
    result = svc.resolve_drift_prediction(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        openmeteo_client=FakeOpenMeteo(None), cmems_client=cmems(),
    )
    assert result["available"] is False


def test_resolver_never_raises_when_openmeteo_errors():
    result = svc.resolve_drift_prediction(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        openmeteo_client=om(wind_error=True), cmems_client=cmems(),
    )
    assert result["available"] is False


# -- router ------------------------------------------------------------------
def _patch(monkeypatch):
    payload = {
        "source": "drift",
        "available": True,
        "trajectory": [{"time": "2024-01-15T12:00:00Z", "lat": 20.0, "lon": 72.0}],
        "summary": {"final_displacement_km": 5.0},
    }
    monkeypatch.setattr(svc, "resolve_drift_prediction", lambda *a, **k: payload)


def test_prediction_route_returns_payload(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import drift

    _patch(monkeypatch)
    app = FastAPI()
    app.include_router(drift.router)
    resp = TestClient(app).get("/api/drift/prediction?lat=20&lon=72&hours=6")
    assert resp.status_code == 200
    assert resp.json()["available"] is True
    assert resp.json()["trajectory"][0]["lat"] == 20.0


def test_prediction_route_rejects_bad_coords(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import drift

    app = FastAPI()
    app.include_router(drift.router)
    resp = TestClient(app).get("/api/drift/prediction?lat=999&lon=72")
    assert resp.status_code == 400

