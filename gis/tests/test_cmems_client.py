"""Unit tests for the CMEMS client (gis/cmems_client.py).

Fully offline: the client takes an injectable ``httpx.Client`` (MockTransport),
mirroring ``test_gibs_client.py`` / ``test_eumetsat_client.py``.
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

from gis.cmems_client import CmemsClient  # noqa: E402

WHEN = datetime(2024, 1, 15, 12, 0, tzinfo=timezone.utc)


def _make_client(handler, api_key="fake-key"):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return CmemsClient(api_key=api_key, http_client=http)


def _time(t):
    return (WHEN + timedelta(hours=t)).isoformat()


def _currents_payload():
    return {
        "hourly": {
            "time": [_time(0), _time(1)],
            "uo": [0.3, 0.3],
            "vo": [-0.2, -0.2],
            "thetao": [29.0, 29.0],
        }
    }


def _waves_payload():
    return {
        "hourly": {
            "time": [_time(0)],
            "VHM0": [1.7],
            "VTM10": [8.0],
            "VDM0": [250.0],
        }
    }


# -- graceful no-key --------------------------------------------------------
def test_returns_none_when_no_api_key():
    client = CmemsClient(api_key="")
    assert client.sst(19.07, 72.83, when=WHEN) is None
    assert client.waves(19.07, 72.83, when=WHEN) is None
    assert client.currents(19.07, 72.83, when=WHEN) is None


# -- currents() --------------------------------------------------------------
def test_currents_parses_grid(monkeypatch):
    monkeypatch.setenv("CMEMS_API_KEY", "fake-key")
    client = _make_client(lambda req: httpx.Response(200, json=_currents_payload()))
    result = client.currents(19.07, 72.83, when=WHEN, hours=2)
    assert result is not None
    assert result["source"] == "cmems"
    assert result["product"] == "GLOBAL_ANALYSIS_FORECAST_PHY_001_024"
    assert result["hourly"][0]["uo"] == 0.3
    assert result["hourly"][0]["vo"] == -0.2
    assert result["hourly"][0]["thetao"] == 29.0


def test_currents_returns_none_on_http_error():
    client = _make_client(lambda req: httpx.Response(500))
    assert client.currents(19.07, 72.83, when=WHEN) is None


def test_currents_returns_none_when_request_raises():
    def boom(req):
        raise httpx.ConnectError("boom", request=req)

    client = _make_client(boom)
    assert client.currents(19.07, 72.83, when=WHEN) is None


def test_currents_returns_none_when_empty_grid():
    client = _make_client(lambda req: httpx.Response(200, json={"hourly": {"time": []}}))
    assert client.currents(19.07, 72.83, when=WHEN) is None


# -- waves() -----------------------------------------------------------------
def test_waves_normalises_cmems_variables():
    client = _make_client(lambda req: httpx.Response(200, json=_waves_payload()))
    result = client.waves(19.07, 72.83, when=WHEN, hours=1)
    assert result is not None
    assert result["product"] == "GLOBAL_ANALYSIS_FORECAST_WAV_001_027"
    assert result["hourly"][0]["wave_height_m"] == 1.7
    assert result["hourly"][0]["wave_period_s"] == 8.0
    assert result["hourly"][0]["wave_direction_deg"] == 250.0


# -- sst() -------------------------------------------------------------------
def test_sst_parses_thetao():
    payload = {"hourly": {"time": [_time(0)], "thetao": [28.8]}}
    client = _make_client(lambda req: httpx.Response(200, json=payload))
    result = client.sst(19.07, 72.83, when=WHEN, hours=1)
    assert result is not None
    assert result["hourly"][0]["sst_c"] == 28.8
