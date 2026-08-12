"""Oil drift prediction resolver (Task 3.8).

Combines **Open-Meteo wind (keyless)** with **CMEMS currents / waves / SST**
into a forward oil-drift prediction: an Euler-integrated trajectory propagating
a spill origin over the forecast window under the surface drift vector:

    drift_velocity = wind_drift + ocean_current + wave_stokes_drift

* ``wind_drift``  = ``WIND_DRIFT_COEFF * wind10``  (standard ~3% lee-side factor)
* ``ocean_current`` = full CMEMS ``uo``/``vo`` (the dominant ocean transport)
* ``stokes_drift`` = ``STOKES_COEFF`` fraction of the wave orbital velocity

Clients are injectable and the function degrades gracefully (never raises):

1. Wind is **always** pulled from Open-Meteo (keyless, reliable) - this is the
   backbone; without it no prediction is possible (``available: false``).
2. Currents, waves and SST come from CMEMS when an API key is set; otherwise
   the free Open-Meteo marine endpoint supplies waves+SST and the prediction
   becomes a wind (and Stokes) drift estimate.
3. Any single upstream failure drops only that term - we never 500 the caller.

See ``backend/app/routers/drift.py`` for the HTTP surface and
``backend/tests/test_drift_resolver.py`` for the offline tests.
"""
from __future__ import annotations

import logging
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[2]  # <repo>/backend
REPO_ROOT = BACKEND.parent  # <repo> (where gis/ lives)
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.config import settings  # noqa: E402

logger = logging.getLogger("app.services.drift_resolver")

# ---------------------------------------------------------------------------
# Physical constants / defaults
# ---------------------------------------------------------------------------
EARTH_RADIUS_M = 6_371_000.0
_SECONDS_PER_HOUR = 3600.0
_MPS_TO_KNOTS = 1.94384

# Standard surface oil-drift fractions (configurable via env, see config.py).
#  - Wind drag: oil moves at roughly 2-4% of the 10 m wind speed (default 3%).
#  - Stokes drift: a small fraction of the wave orbital speed.
DEFAULT_WIND_DRIFT_COEFF = 0.03
DEFAULT_STOKES_COEFF = 0.01

# How far the spill is allowed to run by default (hours).
DEFAULT_FORECAST_HOURS = 48

# Cross-wind uncertainty growth: half-width (km) ~ factor * sqrt(hours elapsed),
# i.e. the drift "ribbon" fans out with time to bound the ensemble spread.
CROSSWIND_FACTOR_KM = 1.0  # km / sqrt(hour)


def parse_when(value: str | None) -> datetime | None:
    """Parse an ISO-8601 string into a tz-aware ``datetime`` (or ``None``)."""
    if not value:
        return None
    raw = value.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def default_origin() -> tuple[float, float]:
    """Centre of the AIS demo box ``(s,w,n,e)`` -> ``(lat, lon)``."""
    s, w, n, e = (float(x) for x in settings.ais_bbox.split(","))
    return ((s + n) / 2.0, (w + e) / 2.0)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (km) between two points."""
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlon / 2) ** 2
    return 2.0 * (EARTH_RADIUS_M / 1000.0) * math.asin(math.sqrt(a))


def initial_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Initial great-circle bearing (deg, 0-360) from point 1 to point 2."""
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    x = math.sin(dlon) * math.cos(rlat2)
    y = math.cos(rlat1) * math.sin(rlat2) - math.sin(rlat1) * math.cos(rlat2) * math.cos(dlon)
    return (math.degrees(math.atan2(x, y)) + 360.0) % 360.0


# ---------------------------------------------------------------------------
# Hourly-series helpers (timezone-safe nearest-neighbour lookup)
# ---------------------------------------------------------------------------
def _series(records: list[dict[str, Any]] | None) -> list[tuple[datetime, dict[str, Any]]]:
    """Parse + sort a list of hourly records by their UTC timestamp."""
    out: list[tuple[datetime, dict[str, Any]]] = []
    for rec in records or []:
        try:
            dt = datetime.fromisoformat(str(rec["time"]).replace("Z", "+00:00"))
        except (ValueError, TypeError, KeyError):
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        out.append((dt.astimezone(timezone.utc), rec))
    out.sort(key=lambda x: x[0])
    return out


def _lookup(series: list[tuple[datetime, dict[str, Any]]], target: datetime) -> dict[str, Any] | None:
    """Nearest hourly record to ``target``, or ``None`` when the series is empty."""
    if not series:
        return None
    best = min(series, key=lambda x: abs((x[0] - target).total_seconds()))
    return best[1]


def _f(rec: dict[str, Any] | None, key: str) -> float | None:
    if rec is None:
        return None
    val = rec.get(key)
    try:
        return float(val)
    except (TypeError, ValueError):
        return None

# ---------------------------------------------------------------------------
# Drift physics helpers
# ---------------------------------------------------------------------------
def _wind_drift_uv(rec: dict[str, Any] | None, coeff: float) -> tuple[float, float]:
    """Fraction of the 10 m wind contributing to oil drift (u, v in m/s)."""
    u = _f(rec, "wind_u_ms")
    v = _f(rec, "wind_v_ms")
    if u is None or v is None:
        return (0.0, 0.0)
    return (coeff * u, coeff * v)


def _stokes_uv(wave_rec: dict[str, Any] | None, coeff: float) -> tuple[float, float]:
    """Small Stokes-drift component from wave height/direction (u, v in m/s)."""
    h = _f(wave_rec, "wave_height_m")
    d = _f(wave_rec, "wave_direction_deg")
    if h is None or d is None:
        return (0.0, 0.0)
    rad = math.radians(d + 180.0)  # toward direction
    return (coeff * h * math.sin(rad), coeff * h * math.cos(rad))


def _advance(lat: float, lon: float, u_ms: float, v_ms: float) -> tuple[float, float]:
    """Euler step of 1 hour from (lat, lon) given surface velocity (u, v) m/s."""
    dlat_rad = v_ms * _SECONDS_PER_HOUR / EARTH_RADIUS_M
    cos_lat = max(0.05, math.cos(math.radians(lat)))
    dlon_rad = u_ms * _SECONDS_PER_HOUR / (EARTH_RADIUS_M * cos_lat)
    new_lat = max(-90.0, min(90.0, lat + math.degrees(dlat_rad)))
    new_lon = (lon + math.degrees(dlon_rad) + 180.0) % 360.0 - 180.0
    return new_lat, new_lon


def _perp_step_deg(lat: float, lon: float, bearing_deg: float, dist_km: float) -> tuple[float, float]:
    """(dlat, dlon) deg for a segment of ``dist_km`` at bearing ``bearing_deg``."""
    rad = math.radians(bearing_deg)
    d_rad = dist_km * 1000.0 / EARTH_RADIUS_M
    cos_lat = max(0.05, math.cos(math.radians(lat)))
    return math.degrees(d_rad * math.cos(rad)), math.degrees(d_rad * math.sin(rad) / cos_lat)


def _compute_trajectory(
    origin_lat: float,
    origin_lon: float,
    when: datetime,
    hours: int,
    wind_series: list[tuple[datetime, dict[str, Any]]],
    current_series: list[tuple[datetime, dict[str, Any]]],
    wave_series: list[tuple[datetime, dict[str, Any]]],
    coeff_w: float,
    coeff_s: float,
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """Integrate the oil parcel forward and return (points, distance summary)."""
    lat, lon = origin_lat, origin_lon
    pts: list[dict[str, Any]] = []
    max_knots = 0.0
    total_km = 0.0
    wind_km = 0.0
    curr_km = 0.0

    def _velocity(t: datetime) -> dict[str, Any]:
        wrec = _lookup(wind_series, t)
        crec = _lookup(current_series, t)
        wvrec = _lookup(wave_series, t)
        wdu, wdv = _wind_drift_uv(wrec, coeff_w)
        cu = _f(crec, "uo") or _f(crec, "u") or 0.0
        cv = _f(crec, "vo") or _f(crec, "v") or 0.0
        su, sv = _stokes_uv(wvrec, coeff_s)
        return {
            "u": wdu + cu + su,
            "v": wdv + cv + sv,
            "wind_u": wdu,
            "wind_v": wdv,
            "cur_u": cu,
            "cur_v": cv,
            "sto_u": su,
            "sto_v": sv,
            "wave_h": _f(wvrec, "wave_height_m"),
            "sst": _f(crec, "thetao") or _f(crec, "sst") or _f(wvrec, "sea_surface_temperature_c"),
        }

    for i in range(hours):
        t = when + timedelta(hours=i)
        vel = _velocity(t)
        speed_ms = math.hypot(vel["u"], vel["v"])
        max_knots = max(max_knots, speed_ms * _MPS_TO_KNOTS)
        pts.append(
            {
                "time": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "lat": round(lat, 5),
                "lon": round(lon, 5),
                "wind_knots": round(math.hypot(vel["wind_u"], vel["wind_v"]) * _MPS_TO_KNOTS, 2),
                "current_knots": round(math.hypot(vel["cur_u"], vel["cur_v"]) * _MPS_TO_KNOTS, 2),
                "stokes_knots": round(math.hypot(vel["sto_u"], vel["sto_v"]) * _MPS_TO_KNOTS, 2),
                "drift_knots": round(speed_ms * _MPS_TO_KNOTS, 2),
                "wave_height_m": round(vel["wave_h"], 2) if vel["wave_h"] is not None else None,
                "sst_c": round(vel["sst"], 2) if vel["sst"] is not None else None,
            }
        )
        wind_km += math.hypot(vel["wind_u"], vel["wind_v"]) * _SECONDS_PER_HOUR / 1000.0
        curr_km += math.hypot(vel["cur_u"], vel["cur_v"]) * _SECONDS_PER_HOUR / 1000.0
        lat, lon = _advance(lat, lon, vel["u"], vel["v"])
        total_km += haversine_km(pts[-1]["lat"], pts[-1]["lon"], lat, lon)

    # Final point at t = when + hours (no advance).
    t_last = when + timedelta(hours=hours)
    vel = _velocity(t_last)
    pts.append(
        {
            "time": t_last.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "wind_knots": round(math.hypot(vel["wind_u"], vel["wind_v"]) * _MPS_TO_KNOTS, 2),
            "current_knots": round(math.hypot(vel["cur_u"], vel["cur_v"]) * _MPS_TO_KNOTS, 2),
            "stokes_knots": round(math.hypot(vel["sto_u"], vel["sto_v"]) * _MPS_TO_KNOTS, 2),
            "drift_knots": round(math.hypot(vel["u"], vel["v"]) * _MPS_TO_KNOTS, 2),
            "wave_height_m": round(vel["wave_h"], 2) if vel["wave_h"] is not None else None,
            "sst_c": round(vel["sst"], 2) if vel["sst"] is not None else None,
        }
    )
    return pts, {"total_km": total_km, "wind_km": wind_km, "current_km": curr_km, "max_knots": max_knots}


# ---------------------------------------------------------------------------
# Public resolver
# ---------------------------------------------------------------------------
def _ribbon(trajectory: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute a cross-wind uncertainty ribbon (left/right polylines)."""
    left: list[list[float]] = []
    right: list[list[float]] = []
    for idx, pt in enumerate(trajectory):
        half_km = CROSSWIND_FACTOR_KM * math.sqrt(idx)  # fans out with time
        if idx < len(trajectory) - 1:
            nxt = trajectory[idx + 1]
            bearing = initial_bearing_deg(pt["lat"], pt["lon"], nxt["lat"], nxt["lon"])
        elif len(trajectory) > 1:
            prv = trajectory[idx - 1]
            bearing = initial_bearing_deg(prv["lat"], prv["lon"], pt["lat"], pt["lon"])
        else:
            bearing = 0.0
        dlat, dlon = _perp_step_deg(pt["lat"], pt["lon"], (bearing + 90.0) % 360.0, half_km)
        left.append([round(pt["lat"] - dlat, 5), round(pt["lon"] - dlon, 5)])
        right.append([round(pt["lat"] + dlat, 5), round(pt["lon"] + dlon, 5)])
    final_half = CROSSWIND_FACTOR_KM * math.sqrt(max(0, len(trajectory) - 1))
    return {
        "left": left,
        "right": right,
        "final_halfwidth_km": round(final_half, 2),
        "note": "ensemble half-width ~ %.1f km * sqrt(hours elapsed)" % CROSSWIND_FACTOR_KM,
    }


def resolve_drift_prediction(
    lat: float | None = None,
    lon: float | None = None,
    *,
    when: datetime | None = None,
    hours: int | None = None,
    openmeteo_client: Any = None,
    cmems_client: Any = None,
) -> dict[str, Any]:
    """Predict an oil-drift trajectory from an origin point.

    * ``lat``/``lon`` - spill origin (defaults to the AIS demo box centre).
    * ``when``        - prediction start (UTC, defaults to now).
    * ``hours``       - forecast length in whole hours (default 48).
    * ``openmeteo_client`` / ``cmems_client`` - injectable for tests.

    Returns a structured ``available`` / ``trajectory`` / ``summary`` payload.
    Never raises - degrades to wind (+ Stokes) drift when CMEMS is unavailable.
    """
    when = when or datetime.now(timezone.utc)
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    when = when.astimezone(timezone.utc)
    hours = hours or int(settings.drift_forecast_hours)
    hours = max(1, min(int(hours), int(settings.drift_max_hours)))
    if lat is None or lon is None:
        lat, lon = default_origin()
    coeff_w = float(settings.wind_drift_coeff)
    coeff_s = float(settings.stokes_coeff)

    # 1) Wind - the always-on keyless backbone.
    wind_data: dict[str, Any] | None = None
    try:
        if openmeteo_client is None:
            from gis.openmeteo_client import OpenMeteoClient

            openmeteo_client = OpenMeteoClient()
        wind_data = openmeteo_client.wind(lat, lon, when=when, hours=hours)
    except Exception as exc:  # noqa: BLE001 - a wind failure must not 500 the API
        logger.warning("Open-Meteo wind lookup failed: %s", exc)

    if not wind_data or not wind_data.get("hourly"):
        return {
            "source": "drift",
            "provider": "Oil Spill Guardian drift model",
            "available": False,
            "origin": {"lat": round(lat, 5), "lon": round(lon, 5)},
            "note": "Wind forecast unavailable (Open-Meteo unreachable); drift cannot be predicted.",
        }
    wind_series = _series(wind_data["hourly"])

    # 2) CMEMS currents / waves / SST, with Open-Meteo marine fallback.
    current_data = None
    wave_data = None
    marine_data = None
    cmems_used = {"currents": False, "waves": False}
    try:
        if cmems_client is None:
            from gis.cmems_client import CmemsClient

            cmems_client = CmemsClient()
        if cmems_client.api_key:
            current_data = cmems_client.currents(lat, lon, when=when, hours=hours)
            cmems_used["currents"] = bool(current_data)
            wave_data = cmems_client.waves(lat, lon, when=when, hours=hours)
            cmems_used["waves"] = bool(wave_data)
        else:
            logger.info("CMEMS_API_KEY not set; drift falls back to wind (+Stokes).")
    except Exception as exc:  # noqa: BLE001
        logger.warning("CMEMS lookup failed: %s", exc)

    if not wave_data and openmeteo_client is not None:
        try:
            marine_data = openmeteo_client.marine(lat, lon, when=when, hours=hours)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Open-Meteo marine fallback failed: %s", exc)

    current_series = _series(current_data["hourly"]) if current_data else []
    wave_source = wave_data if wave_data else marine_data
    wave_series = _series(wave_source["hourly"]) if wave_source else []


    # 3) Integrate the parcel forward.
    trajectory, dist = _compute_trajectory(
        lat, lon, when, hours, wind_series, current_series, wave_series, coeff_w, coeff_s
    )
    final_pos = {"lat": trajectory[-1]["lat"], "lon": trajectory[-1]["lon"]}
    final_km = haversine_km(lat, lon, final_pos["lat"], final_pos["lon"])
    bearing = initial_bearing_deg(lat, lon, final_pos["lat"], final_pos["lon"])

    if dist["current_km"] > dist["wind_km"] and dist["current_km"] > 0.0:
        dominant = "cmems-currents"
    elif dist["wind_km"] > 0.0:
        dominant = "wind"
    else:
        dominant = "ocean-currents"

    return {
        "source": "drift",
        "provider": "Oil Spill Guardian drift model",
        "model": "Euler(1h) surface drift = wind(coeff) + CMEMS current + wave Stokes",
        "available": True,
        "origin": {"lat": round(lat, 5), "lon": round(lon, 5)},
        "forecast_hours": hours,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "coefficients": {"wind_drift": coeff_w, "stokes": coeff_s},
        "sources": {
            "wind": "open-meteo",
            "currents": "cmems" if cmems_used["currents"] else "none",
            "waves": "cmems" if cmems_used["waves"] else ("open-meteo" if marine_data else "none"),
            "sst": "cmems" if cmems_used["currents"] else ("open-meteo" if marine_data else "none"),
        },
        "summary": {
            "total_drift_km": round(dist["total_km"], 2),
            "final_displacement_km": round(final_km, 2),
            "bearing_deg": round(bearing, 1),
            "final_position": final_pos,
            "dominant_driver": dominant,
            "max_drift_speed_knots": round(dist["max_knots"], 2),
        },
        "ribbon": _ribbon(trajectory),
        "trajectory": trajectory,
    }

