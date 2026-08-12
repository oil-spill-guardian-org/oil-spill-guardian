"""Unit tests for the Open-Meteo client (gis/openmeteo_client.py).

The client is fully offline-testable via an injectable ``httpx.Client`` with a
``MockTransport`` (same pattern as ``test_gibs_client.py``), so every test runs
without any network access.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from gis.openmeteo_client import OpenMeteoClient, wind_vector  # noqa: E402

WHEN = datetime(2024, 1, 15, 12, 0, tzinfo=timezone.utc)


def _make_client(handler):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenMeteoClient(http_client=http)


def _wind_payload():
    """Two hours of steady wind FROM 90 deg (east) at 36 km/h (= 10 m/s)."""
    t0 = WHEN.strftime("%Y-%m-%dT%H:00")
    t1 = (WHEN + timedelta(hours=1)).strftime("%Y-%m-%dT%H:00")
    return {
        "latitude": 19.07,
        "longitude": 72.83,
        "hourly": {
            "time": [t0, t1],
            "wind_speed_10m": [36.0, 36.0],
            "wind_direction_10m": [90.0, 90.0],
            "wind_gusts_10m": [43.2, 43.2],
            "wind_speed_100m": [54.0, 54.0],
            "wind_direction_100m": [90.0, 90.0],
        },
        "hourly_units": {"wind_speed_10m": "km/h", "wind_direction_10m": "deg"},
    }


def _marine_payload():
    t0 = WHEN.strftime("%Y-%m-%dT%H:00")
    return {
        "latitude": 19.07,
        "longitude": 72.83,
        "hourly": {
            "time": [t0],
            "wave_height": [1.7],
            "wave_direction": [250.0],
            "wave_period": [8.0],
            "swell_wave_height": [1.5],
            "swell_wave_direction": [251.0],
            "swell_wave_period": [7.0],
            "sea_surface_temperature": [29.1],
        },
        "hourly_units": {"wave_height": "m", "sea_surface_temperature": "degC"},
    }


# -- pure vector math --------------------------------------------------------
def test_wind_vector_from_north_blows_south():
    # Wind FROM 0 deg (from north) -> parcel moves to the south (v negative).
    u, v, speed, _ = wind_vector(36.0, 0.0)  # 36 km/h = 10 m/s
    assert abs(u) < 1e-9
    assert round(v, 3) == -10.0

def test_wind_vector_from_east_blows_west():
    u, v, speed, _ = wind_vector(36.0, 90.0)
    assert round(u, 3) == -10.0
    assert abs(v) < 1e-9

def test_wind_vector_none_speed_is_zero():
    assert wind_vector(None, 90.0) == (0.0, 0.0, 0.0, 0.0)


# -- wind() ----------------------------------------------------------------
def test_wind_parses_uv_components():
    client = _make_client(lambda req: httpx.Response(200, json=_wind_payload()))
    result = client.wind(19.07, 72.83, when=WHEN, hours=2)
    assert result is not None
    assert result["source"] == "open-meteo"
    assert len(result["hourly"]) == 2
    first = result["hourly"][0]
    assert round(first["wind_u_ms"], 3) == -10.0  # 36 km/h -> 10 m/s, FROM 90
    assert round(first["wind_v_ms"], 3) == 0.0
    assert round(first["wind_speed_ms"], 3) == 10.0

def test_wind_returns_none_on_http_error():
    client = _make_client(lambda req: httpx.Response(500))
    assert client.wind(19.07, 72.83, when=WHEN) is None

def test_wind_returns_none_when_request_raises():
    def boom(req):
        raise httpx.ConnectError("boom", request=req)
    client = _make_client(boom)
    assert client.wind(19.07, 72.83, when=WHEN) is None

def test_wind_returns_none_when_empty():
    client = _make_client(lambda req: httpx.Response(200, json={"hourly": {"time": []}}))
    assert client.wind(19.07, 72.83, when=WHEN) is None


# -- marine() ---------------------------------------------------------------
def test_marine_parses_waves_and_sst():
    client = _make_client(lambda req: httpx.Response(200, json=_marine_payload()))
    result = client.marine(19.07, 72.83, when=WHEN, hours=1)
    assert result is not None
    rec = result["hourly"][0]
    assert rec["wave_height_m"] == 1.7
    assert rec["wave_direction_deg"] == 250.0
    assert rec["sea_surface_temperature_c"] == 29.1

def test_marine_returns_none_on_failure():
    client = _make_client(lambda req: httpx.Response(404))
    assert client.marine(19.07, 72.83, when=WHEN) is None
