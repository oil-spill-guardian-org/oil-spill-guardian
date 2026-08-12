"""Tests for the drift forecast service and API router (Task 3.9).

Fully offline: the Open-Meteo and CMEMS clients are injected as fakes that
return deterministic hourly grids, so no network is ever touched. The router is
exercised by monkeypatching the resolver (as in ``test_drift_resolver``).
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

from app.services import forecast as svc

WHEN = datetime(2024, 1, 15, 12, 0, tzinfo=UTC)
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


# -- forecast: real mode -----------------------------------------------------
def test_forecast_available_with_trajectory_and_confidence():
    result = svc.resolve_forecast(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        openmeteo_client=om(marine=marine_payload()), cmems_client=cmems(),
    )
    assert result["available"] is True
    assert len(result["trajectory"]) == 4  # 3 hours + final
    assert result["trajectory"][0]["lat"] == round(ORIGIN[0], 5)
    assert result["trajectory"][0]["lon"] == round(ORIGIN[1], 5)
    # Confidence must be present and in 0..1.
    assert "confidence" in result
    assert 0.0 <= result["confidence"]["score"] <= 1.0
    assert result["confidence"]["band"] in ("low", "medium", "high")


def test_forecast_uses_cmems_currents_when_keyed():
    result = svc.resolve_forecast(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        openmeteo_client=om(),
        cmems_client=cmems(api_key="k", currents=currents_payload(2.0, 2.0)),
    )
    assert result["available"] is True
    assert result["sources"]["currents"] == "cmems"
    # Strong northward current -> the parcel must move north from the origin.
    assert result["trajectory"][1]["lat"] > result["trajectory"][0]["lat"]


def test_forecast_available_false_when_wind_unavailable():
    result = svc.resolve_forecast(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        openmeteo_client=FakeOpenMeteo(None), cmems_client=cmems(),
    )
    assert result["available"] is False
    assert result["confidence"]["score"] == 0.0


def test_forecast_never_raises_when_openmeteo_errors():
    result = svc.resolve_forecast(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        openmeteo_client=om(wind_error=True), cmems_client=cmems(),
    )
    assert result["available"] is False


def test_forecast_hours_capped_at_72():
    result = svc.resolve_forecast(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=100,
        openmeteo_client=om(), cmems_client=cmems(),
    )
    assert result["forecast_hours"] == 72


def test_forecast_provenance_links():
    result = svc.resolve_forecast(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=3,
        spill_detection_id=42, anomaly_id=7,
        openmeteo_client=om(), cmems_client=cmems(),
    )
    assert result["spill_detection_id"] == 42
    assert result["anomaly_id"] == 7


# -- forecast: mock mode -----------------------------------------------------
def test_forecast_mock_mode_clearly_labelled(monkeypatch):
    monkeypatch.setenv("DRIFT_MOCK", "1")
    result = svc.resolve_forecast(
        ORIGIN[0], ORIGIN[1], when=WHEN, hours=24,
        openmeteo_client=om(), cmems_client=cmems(),
    )
    assert result["available"] is True
    assert result["mock"] is True
    assert "MOCK" in result["provider"]
    assert "MOCK" in result["note"]
    assert len(result["trajectory"]) == 25  # 24 hours + final
    assert result["confidence"]["score"] == 0.0


def test_forecast_mock_mode_deterministic(monkeypatch):
    monkeypatch.setenv("DRIFT_MOCK", "1")
    r1 = svc.resolve_forecast(ORIGIN[0], ORIGIN[1], when=WHEN, hours=24)
    r2 = svc.resolve_forecast(ORIGIN[0], ORIGIN[1], when=WHEN, hours=24)
    assert r1["trajectory"] == r2["trajectory"]


# -- router ------------------------------------------------------------------
def _patch_router(monkeypatch, payload):
    """Patch the router's own ``resolve_forecast`` reference (deterministic)."""
    from app.routers import forecast

    monkeypatch.setattr(forecast, "resolve_forecast", lambda *a, **k: payload)


def test_forecast_route_returns_payload(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import forecast

    _patch_router(
        monkeypatch,
        {
            "source": "forecast",
            "available": True,
            "trajectory": [{"time": "2024-01-15T12:00:00Z", "lat": 20.0, "lon": 72.0}],
            "summary": {"final_displacement_km": 5.0},
            "confidence": {"score": 0.8, "band": "high"},
        },
    )
    app = FastAPI()
    app.include_router(forecast.router)
    resp = TestClient(app).get("/api/forecast?lat=20&lon=72&hours=6")
    assert resp.status_code == 200
    assert resp.json()["available"] is True
    assert resp.json()["trajectory"][0]["lat"] == 20.0
    assert resp.json()["confidence"]["score"] == 0.8


def test_forecast_route_rejects_bad_coords(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import forecast

    app = FastAPI()
    app.include_router(forecast.router)
    resp = TestClient(app).get("/api/forecast?lat=999&lon=72")
    assert resp.status_code == 400


def test_forecast_route_rejects_hours_over_72(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.routers import forecast

    app = FastAPI()
    app.include_router(forecast.router)
    resp = TestClient(app).get("/api/forecast?lat=20&lon=72&hours=100")
    assert resp.status_code == 422