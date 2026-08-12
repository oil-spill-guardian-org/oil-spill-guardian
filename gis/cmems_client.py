"""CMEMS (Copernicus Marine Service) currents / waves / SST client.

Copernicus Marine provides global ocean analysis & forecast products (physics
currents + SST, and waves) via its Motu HTTP subset service. This client is the
ocean-physics half of the oil-drift prediction (Task 3.8): it supplies the
current u/v, wave height/direction and sea-surface temperature that the drift
resolver combines with the Open-Meteo wind.

Design rules (mirror ``gis/eumetsat_client.py``):
* Thin client - only ``httpx`` required (no xarray/netCDF4).
* Injectable ``httpx.Client`` so the client is fully unit-testable offline.
* Returns ``None`` gracefully when the API key is missing or the request fails
  (never raises on the happy-path caller) -> the resolver degrades to the
  always-on Open-Meteo wind-driven drift.
* Realistic CMEMS product / variable identifiers (so a real key works against
  the real catalogue). The Motu service normally answers with a **netCDF**
  payload; this thin client parses the JSON subset representation used by CMEMS
  data APIs / tests. Full netCDF -> grid parsing (xarray) is deferred to a lazy
  downstream step, exactly how ``gis/sentinel_client`` defers rasterio reads of
  cached TIFFs. When the parser is absent the resolver simply falls back.

Endpoints / products:
* Ocean currents + SST: ``GLOBAL_ANALYSIS_FORECAST_PHY_001_024``
  variables ``uo`` (eastward vel.), ``vo`` (northward vel.), ``thetao``/``sst``.
* Waves: ``GLOBAL_ANALYSIS_FORECAST_WAV_001_027``
  variables ``VHM0`` (sig. wave height), ``VTM10`` (period), ``VDM0`` (dir.).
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

logger = logging.getLogger("gis.cmems_client")

# Real CMEMS catalogue surface. The Motu HTTP subsetter lives under
# /motu-api on both the legacy and current hosts.
CMEMS_API_BASE = "https://data.marine.copernicus.eu/motu-api"

# Real CMEMS product identifiers.
PRODUCT_CURRENTS = "GLOBAL_ANALYSIS_FORECAST_PHY_001_024"  # currents + SST
PRODUCT_WAVES = "GLOBAL_ANALYSIS_FORECAST_WAV_001_027"  # waves
PRODUCT_SST = "GLOBAL_ANALYSIS_FORECAST_PHY_001_024"  # SST from physics product

# Standard CMEMS variable identifiers.
VAR_CURRENTS = ("uo", "vo")
VAR_SST = ("thetao",)
VAR_WAVES = ("VHM0", "VTM10", "VDM0")

# Mumbai demo box centre (lat, lon) - the seeded point used by probes.
MUMBAI_LAT = 19.07
MUMBAI_LON = 72.83

_MPS_TO_KNOTS = 1.94384


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return default


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


class CmemsClient:
    """Thin CMEMS subset client for point time-series (currents/waves/SST)."""

    def __init__(
        self,
        api_key: str | None = None,
        base: str | None = None,
        http_client: Any = None,
    ) -> None:
        self.api_key = api_key or _env("CMEMS_API_KEY", default="")
        self.base = (base or _env("CMEMS_BASE", default=CMEMS_API_BASE)).rstrip("/")
        self._http_client = http_client

    # -- internals -----------------------------------------------------------
    def _client(self) -> httpx.Client:
        if self._http_client is not None:
            return self._http_client
        headers: dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return httpx.Client(base_url=self.base, headers=headers, timeout=30.0)

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """GET ``path`` and return parsed JSON, or ``None`` on any failure."""
        if not self.api_key:
            logger.warning("CMEMS_API_KEY not set; returning None.")
            return None
        try:
            with self._client() as client:
                resp = client.get(f"{self.base}{path}", params=params)
            if resp.status_code != 200:
                logger.warning("CMEMS %s -> HTTP %s", path, resp.status_code)
                return None
            return resp.json()
        except Exception as exc:  # noqa: BLE001 - degrade, never raise into the resolver
            logger.warning("CMEMS request failed for %s: %s", path, exc)
            return None

    @staticmethod
    def _time_window(when: datetime | None, hours: int) -> tuple[str, str]:
        when = when or datetime.now(timezone.utc)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        end = when
        start = when - timedelta(hours=hours)
        return _iso(start), _iso(end)

    @staticmethod
    def _hourly_grid(data: dict[str, Any], var_keys: tuple[str, ...]) -> list[dict[str, Any]] | None:
        """Pull aligned per-hour values for ``var_keys`` out of a JSON grid."""
        hdata = data.get("hourly", {}) or data.get("data", {}) or {}
        times = hdata.get("time") or []
        if not times:
            return None
        out: list[dict[str, Any]] = []
        for i, t in enumerate(times):
            rec: dict[str, Any] = {"time": t}
            for k in var_keys:
                arr = hdata.get(k)
                val = arr[i] if arr and i < len(arr) else None
                rec[k] = val
            out.append(rec)
        return out

    # -- public API ----------------------------------------------------------
    def currents(
        self, lat: float, lon: float, *, when: datetime | None = None, hours: int = 24
    ) -> dict[str, Any] | None:
        """Point time-series of ocean currents (uo/vo) + SST (m/s, degC)."""
        t0, t1 = self._time_window(when, hours)
        params = {
            "product": PRODUCT_CURRENTS,
            "variables": ",".join(VAR_CURRENTS + VAR_SST),
            "lat": lat,
            "lon": lon,
            "start": t0,
            "end": t1,
        }
        data = self._get("/point/currents", params=params)
        if data is None:
            return None
        hourly = self._hourly_grid(data, VAR_CURRENTS + VAR_SST)
        if hourly is None:
            return None
        return {
            "source": "cmems",
            "provider": "Copernicus Marine Service (CMEMS)",
            "product": PRODUCT_CURRENTS,
            "variables": list(VAR_CURRENTS + VAR_SST),
            "lat": lat,
            "lon": lon,
            "time_window": {"start": t0, "end": t1},
            "hourly": hourly,
            "units": {"uo": "m/s", "vo": "m/s", "thetao": "degC"},
        }

    def waves(
        self, lat: float, lon: float, *, when: datetime | None = None, hours: int = 24
    ) -> dict[str, Any] | None:
        """Point time-series of waves (VHM0 height, VTM10 period, VDM0 dir.)."""
        t0, t1 = self._time_window(when, hours)
        params = {
            "product": PRODUCT_WAVES,
            "variables": ",".join(VAR_WAVES),
            "lat": lat,
            "lon": lon,
            "start": t0,
            "end": t1,
        }
        data = self._get("/point/waves", params=params)
        if data is None:
            return None
        hourly = self._hourly_grid(data, VAR_WAVES)
        if hourly is None:
            return None
        # Normalise to friendly key names for the drift resolver.
        norm: list[dict[str, Any]] = []
        for rec in hourly:
            norm.append(
                {
                    "time": rec["time"],
                    "wave_height_m": rec["VHM0"],
                    "wave_period_s": rec["VTM10"],
                    "wave_direction_deg": rec["VDM0"],
                }
            )
        return {
            "source": "cmems",
            "provider": "Copernicus Marine Service (CMEMS)",
            "product": PRODUCT_WAVES,
            "variables": list(VAR_WAVES),
            "lat": lat,
            "lon": lon,
            "time_window": {"start": t0, "end": t1},
            "hourly": norm,
            "units": {"wave_height": "m", "wave_period": "s", "wave_direction": "deg"},
        }

    def sst(
        self, lat: float, lon: float, *, when: datetime | None = None, hours: int = 24
    ) -> dict[str, Any] | None:
        """Point time-series of sea-surface temperature (degC)."""
        t0, t1 = self._time_window(when, hours)
        params = {
            "product": PRODUCT_SST,
            "variables": ",".join(VAR_SST),
            "lat": lat,
            "lon": lon,
            "start": t0,
            "end": t1,
        }
        data = self._get("/point/sst", params=params)
        if data is None:
            return None
        hourly = self._hourly_grid(data, VAR_SST)
        if hourly is None:
            return None
        norm = [{"time": r["time"], "sst_c": r["thetao"]} for r in hourly]
        return {
            "source": "cmems",
            "provider": "Copernicus Marine Service (CMEMS)",
            "product": PRODUCT_SST,
            "variables": list(VAR_SST),
            "lat": lat,
            "lon": lon,
            "time_window": {"start": t0, "end": t1},
            "hourly": norm,
            "units": {"sst": "degC"},
        }

