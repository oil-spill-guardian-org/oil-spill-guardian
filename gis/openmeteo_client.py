"""Open-Meteo ocean & wind client (keyless).

Open-Meteo (https://open-meteo.com) provides **free, global, keyless** weather
and marine forecasts. This client is the always-available backbone of the oil
drift prediction (Task 3.8): it supplies the 10 m / 100 m wind time-series that
drive the wind-driven component of the drift, and (via the marine endpoint) a
free wave + sea-surface-temperature fallback when CMEMS is unavailable.

Design rules (mirror ``gis/gibs_client.py`` / ``gis/eumetsat_client.py``):
* Thin client - only ``httpx`` required (no heavy GIS deps).
* Injectable ``httpx.Client`` so the client is fully unit-testable offline.
* Returns ``None`` gracefully on any HTTP error / parse failure (never raises
  on the happy-path caller) so the resolver can degrade to wind-driven drift.
* Wind speeds arrive in km/h and directions are meteorological (``from``);
  both are normalised to SI (m/s) eastward/northward (u/v) components so the
  drift resolver can add them to CMEMS currents directly.
"""
from __future__ import annotations

import logging
import math
import os
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional at runtime
    pass

logger = logging.getLogger("gis.openmeteo_client")

# ---------------------------------------------------------------------------
# Endpoints / defaults
# ---------------------------------------------------------------------------
OPENMETEO_FORECAST_BASE = "https://api.open-meteo.com/v1"
OPENMETEO_MARINE_BASE = "https://marine-api.open-meteo.com/v1"

# Hourly wind variables (forecast endpoint). 10 m is the standard drag-height
# reference; 100 m is included because the wind-drift coefficient is calibrated
# to 10 m.
DEFAULT_WIND_VARS = (
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "wind_speed_100m",
    "wind_direction_100m",
)

# Default marine (waves + SST) variables. SST only comes from the marine API.
DEFAULT_MARINE_VARS = (
    "wave_height",
    "wave_direction",
    "wave_period",
    "swell_wave_height",
    "swell_wave_direction",
    "swell_wave_period",
    "sea_surface_temperature",
)

# Mumbai demo box centre (lat, lon) - the seeded point used by probes.
MUMBAI_LAT = 19.07
MUMBAI_LON = 72.83

# Wind speed units returned by Open-Meteo are km/h; convert to m/s.
_KMH_TO_MPS = 1.0 / 3.6
_MPS_TO_KNOTS = 1.94384


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def wind_vector(speed_kmh: float | None, direction_deg: float | None) -> tuple[float, float, float, float]:
    """Convert a meteorological wind (from-direction) to motion vectors.

    Open-Meteo reports wind *speed* in km/h and *direction* in degrees true
    (**from** which the wind blows). Ocean-drift maths needs the *toward*
    velocity in m/s as (east, north) components, so::

        toward = direction + 180
        u (east) = speed_mps * sin(toward) = -speed_mps * sin(direction)
        v (north) = speed_mps * cos(toward) = -speed_mps * cos(direction)

    Returns ``(u_ms, v_ms, speed_ms, gust_ms)``; any None input yields 0.0 for
    the derived values (speed_ms is the scalar speed in m/s, gust_ms likewise).
    """
    if speed_kmh is None:
        return 0.0, 0.0, 0.0, 0.0
    speed_ms = float(speed_kmh) * _KMH_TO_MPS
    if direction_deg is None:
        return 0.0, 0.0, speed_ms, 0.0
    rad = math.radians(float(direction_deg))
    # toward direction = from direction + 180 deg
    u = -speed_ms * math.sin(rad)  # eastward
    v = -speed_ms * math.cos(rad)  # northward
    return u, v, speed_ms, 0.0  # gust filled by caller


class OpenMeteoClient:
    """Thin keyless client for the Open-Meteo Forecast & Marine APIs."""

    def __init__(
        self,
        forecast_base: str = OPENMETEO_FORECAST_BASE,
        marine_base: str = OPENMETEO_MARINE_BASE,
        http_client: Any = None,
    ) -> None:
        self.forecast_base = forecast_base
        self.marine_base = marine_base
        self._http_client = http_client

    def _client(self) -> httpx.Client:
        if self._http_client is not None:
            return self._http_client
        return httpx.Client(timeout=30.0, follow_redirects=True)

    @staticmethod
    def _window_times(when: datetime | None, hours: int) -> tuple[str, str]:
        """Return (start_date, end_date) ISO date strings for the forecast window."""
        when = when or datetime.now(timezone.utc)
        start = when - timedelta(days=1)  # include past days so re-forecasts exist
        end = when + timedelta(hours=hours)
        return start.date().isoformat(), end.date().isoformat()

    # -- public API -----------------------------------------------------------
    def wind(
        self,
        lat: float,
        lon: float,
        *,
        when: datetime | None = None,
        hours: int = 24,
        variables: tuple[str, ...] | None = None,
    ) -> dict[str, Any] | None:
        """Fetch hourly wind forecast (10 m + 100 m) at (lat, lon).

        Returns a structured payload with per-hour u/v (m/s) components, or
        ``None`` when the request fails.
        """
        when = when or datetime.now(timezone.utc)
        start_date, end_date = self._window_times(when, hours)
        hourly = ",".join(variables or DEFAULT_WIND_VARS)
        params: dict[str, Any] = {
            "latitude": lat,
            "longitude": lon,
            "hourly": hourly,
            "start_date": start_date,
            "end_date": end_date,
            "timezone": "UTC",
        }
        try:
            resp = self._client().get(f"{self.forecast_base}/forecast", params=params)
            if resp.status_code != 200:
                logger.warning("Open-Meteo wind -> HTTP %s", resp.status_code)
                return None
            data = resp.json()
        except Exception as exc:  # noqa: BLE001 - never raise into the resolver
            logger.warning("Open-Meteo wind request failed: %s", exc)
            return None

        hdata = data.get("hourly", {}) or {}
        times = hdata.get("time") or []
        if not times:
            return None

        records: list[dict[str, Any]] = []
        for i, t in enumerate(times):
            s10 = hdata.get("wind_speed_10m", [None] * len(times))[i]
            d10 = hdata.get("wind_direction_10m", [None] * len(times))[i]
            g10 = hdata.get("wind_gusts_10m", [None] * len(times))[i]
            u, v, speed_ms, _ = wind_vector(s10, d10)
            if g10 is not None:
                _, _, _, gust_ms = wind_vector(g10, d10)
            else:
                gust_ms = None
            records.append(
                {
                    "time": t,
                    "wind_speed_ms": round(speed_ms, 3),
                    "wind_direction_deg": d10,
                    "wind_u_ms": round(u, 3),
                    "wind_v_ms": round(v, 3),
                    "wind_gusts_ms": round(gust_ms, 3) if gust_ms is not None else None,
                    "wind_speed_knots": round(speed_ms * _MPS_TO_KNOTS, 2),
                }
            )

        return {
            "source": "open-meteo",
            "provider": "Open-Meteo (free, keyless)",
            "endpoint": f"{self.forecast_base}/forecast",
            "lat": data.get("latitude", lat),
            "lon": data.get("longitude", lon),
            "hourly": records,
            "units": {"wind_speed": "m/s", "wind_direction": "deg", "wind_u": "m/s", "wind_v": "m/s"},
        }

    def marine(
        self,
        lat: float,
        lon: float,
        *,
        when: datetime | None = None,
        hours: int = 24,
        variables: tuple[str, ...] | None = None,
    ) -> dict[str, Any] | None:
        """Fetch hourly waves + SST (keyless marine fallback) at (lat, lon).

        Returns a structured payload or ``None``. Used by the resolver as a free
        fallback for wave-driven Stokes drift and SST context when CMEMS is
        unavailable.
        """
        when = when or datetime.now(timezone.utc)
        start_date, end_date = self._window_times(when, hours)
        hourly = ",".join(variables or DEFAULT_MARINE_VARS)
        params: dict[str, Any] = {
            "latitude": lat,
            "longitude": lon,
            "hourly": hourly,
            "start_date": start_date,
            "end_date": end_date,
            "timezone": "UTC",
        }
        try:
            resp = self._client().get(f"{self.marine_base}/marine", params=params)
            if resp.status_code != 200:
                logger.warning("Open-Meteo marine -> HTTP %s", resp.status_code)
                return None
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Open-Meteo marine request failed: %s", exc)
            return None

        hdata = data.get("hourly", {}) or {}
        times = hdata.get("time") or []
        if not times:
            return None

        def _val(key: str, i: int) -> float | None:
            arr = hdata.get(key)
            if not arr or i >= len(arr) or arr[i] is None:
                return None
            return float(arr[i])

        records: list[dict[str, Any]] = []
        for i, t in enumerate(times):
            wh = _val("wave_height", i)
            wd = _val("wave_direction", i)
            wp = _val("wave_period", i)
            swh = _val("swell_wave_height", i)
            swd = _val("swell_wave_direction", i)
            swp = _val("swell_wave_period", i)
            sst = _val("sea_surface_temperature", i)
            # vectorise wave direction (from) -> motion (toward) for Stokes drift
            wu = None
            wv = None
            if wh is not None and wd is not None:
                rad = math.radians(wd + 180.0)
                wu = round(wh * math.sin(rad), 4)
                wv = round(wh * math.cos(rad), 4)
            records.append(
                {
                    "time": t,
                    "wave_height_m": wh,
                    "wave_direction_deg": wd,
                    "wave_period_s": wp,
                    "swell_wave_height_m": swh,
                    "swell_wave_direction_deg": swd,
                    "swell_wave_period_s": swp,
                    "wave_u_ms": wu,
                    "wave_v_ms": wv,
                    "sea_surface_temperature_c": sst,
                }
            )

        return {
            "source": "open-meteo",
            "provider": "Open-Meteo Marine (free, keyless)",
            "endpoint": f"{self.marine_base}/marine",
            "lat": data.get("latitude", lat),
            "lon": data.get("longitude", lon),
            "hourly": records,
            "units": {
                "wave_height": "m",
                "wave_direction": "deg",
                "wave_period": "s",
                "sea_surface_temperature": "degC",
            },
        }
