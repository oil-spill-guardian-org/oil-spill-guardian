"""Drift forecast service (Task 3.9)."""
from __future__ import annotations

import logging
import math
import os
from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import settings

logger = logging.getLogger("app.services.forecast")

MOCK_ENV = "DRIFT_MOCK"
W_DATA_QUALITY = 0.5
W_ENSEMBLE = 0.3
W_HORIZON = 0.2
HORIZON_FLOOR = 0.5
MAX_FORECAST_HOURS = 72


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _mock_trajectory(
    lat: float, lon: float, when: datetime, hours: int
) -> list[dict[str, Any]]:
    """Deterministic synthetic trajectory for demo/dev (clearly labelled)."""
    pts: list[dict[str, Any]] = []
    cur_lat, cur_lon = lat, lon
    # Steady south-west drift ~0.3 m/s (mock).
    u_ms, v_ms = -0.2, -0.2
    for i in range(hours + 1):
        t = when + timedelta(hours=i)
        pts.append(
            {
                "time": t.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "lat": round(cur_lat, 5),
                "lon": round(cur_lon, 5),
                "wind_knots": 0.0,
                "current_knots": round(math.hypot(u_ms, v_ms) * 1.94384, 2),
                "stokes_knots": 0.0,
                "drift_knots": round(math.hypot(u_ms, v_ms) * 1.94384, 2),
                "wave_height_m": None,
                "sst_c": None,
            }
        )
        # Advance (Euler 1h).
        dlat = v_ms * 3600.0 / 6_371_000.0
        dlon = u_ms * 3600.0 / (6_371_000.0 * max(0.05, math.cos(math.radians(cur_lat))))
        cur_lat += math.degrees(dlat)
        cur_lon += math.degrees(dlon)
    return pts


def _mock_forecast(
    lat: float, lon: float, when: datetime, hours: int
) -> dict[str, Any]:
    """Build a clearly-labelled mock forecast payload (demo/dev only)."""
    trajectory = _mock_trajectory(lat, lon, when, hours)
    final = trajectory[-1]
    return {
        "source": "forecast",
        "provider": "Oil Spill Guardian drift forecast model (MOCK)",
        "model": "MOCK deterministic drift (demo/dev only - not operational)",
        "available": True,
        "mock": True,
        "note": "MOCK/DEMO MODE - synthetic trajectory, not a real forecast. "
        "Set DRIFT_MOCK=0 (or unset) for real metocean data.",
        "origin": {"lat": round(lat, 5), "lon": round(lon, 5)},
        "forecast_hours": hours,
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "sources": {
            "wind": "mock",
            "currents": "mock",
            "waves": "mock",
            "sst": "mock",
        },
        "coefficients": {"wind_drift": 0.0, "stokes": 0.0},
        "summary": {
            "total_drift_km": 0.0,
            "final_displacement_km": 0.0,
            "bearing_deg": 0.0,
            "final_position": {"lat": final["lat"], "lon": final["lon"]},
            "dominant_driver": "mock",
            "max_drift_speed_knots": 0.0,
        },
        "ribbon": {
            "left": [[round(lat, 5), round(lon, 5)]],
            "right": [[round(lat, 5), round(lon, 5)]],
            "final_halfwidth_km": 0.0,
            "note": "mock ribbon",
        },
        "trajectory": trajectory,
        "confidence": {
            "score": 0.0,
            "data_quality": 0.0,
            "ensemble_spread": 0.0,
            "forecast_horizon": 0.0,
            "band": "low",
            "breakdown": "Mock data - confidence 0 by design.",
        },
    }


def _confidence(
    drift_result: dict[str, Any], hours: int
) -> dict[str, Any]:
    """Compute a 0..1 confidence score for a real drift result."""
    # 1) Data quality: wind always present; currents/waves add to it.
    sources = drift_result.get("sources", {})
    data_quality = 0.4  # wind backbone
    if sources.get("currents") not in (None, "", "none"):
        data_quality += 0.3
    if sources.get("waves") not in (None, "", "none"):
        data_quality += 0.2
    if sources.get("sst") not in (None, "", "none"):
        data_quality += 0.1
    data_quality = _clamp01(data_quality)

    # 2) Ensemble spread: tighter ribbon = higher confidence.
    ribbon = drift_result.get("ribbon", {})
    halfwidth = float(ribbon.get("final_halfwidth_km", 0.0) or 0.0)
    # Halfwidth grows ~ sqrt(hours); normalise against a 20 km reference.
    ensemble_spread = _clamp01(1.0 - (halfwidth / 20.0))

    # 3) Forecast horizon: longer forecasts are less certain.
    horizon = _clamp01(1.0 - (1.0 - HORIZON_FLOOR) * (hours / MAX_FORECAST_HOURS))

    score = (
        W_DATA_QUALITY * data_quality
        + W_ENSEMBLE * ensemble_spread
        + W_HORIZON * horizon
    )
    score = _clamp01(score)

    if score >= 0.8:
        band = "high"
    elif score >= 0.6:
        band = "medium"
    else:
        band = "low"

    return {
        "score": round(score, 4),
        "data_quality": round(data_quality, 4),
        "ensemble_spread": round(ensemble_spread, 4),
        "forecast_horizon": round(horizon, 4),
        "band": band,
        "breakdown": (
            f"data_quality={data_quality:.2f} (sources={sources}), "
            f"ensemble_spread={ensemble_spread:.2f} (halfwidth={halfwidth:.1f}km), "
            f"forecast_horizon={horizon:.2f} ({hours}h)"
        ),
    }


def resolve_forecast(
    lat: float | None = None,
    lon: float | None = None,
    *,
    when: datetime | None = None,
    hours: int | None = None,
    spill_detection_id: int | None = None,
    anomaly_id: int | None = None,
    openmeteo_client: Any = None,
    cmems_client: Any = None,
) -> dict[str, Any]:
    """Predict the slick trajectory for the next 24-72 hours.

    * ``lat``/``lon`` - spill origin (defaults to the AIS demo box centre).
    * ``when``        - forecast start (UTC, defaults to now).
    * ``hours``       - forecast length in whole hours (default 48, max 72).
    * ``spill_detection_id`` / ``anomaly_id`` - optional provenance links.
    * ``openmeteo_client`` / ``cmems_client`` - injectable for tests.

    Returns a structured payload with ``trajectory`` (24-72h path),
    ``confidence`` (0..1 probability), and ``available`` flag.
    Never raises - degrades to ``available: false`` or mock mode.
    """
    when = when or datetime.now(UTC)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    when = when.astimezone(UTC)
    hours = hours or int(settings.drift_forecast_hours)
    hours = max(1, min(int(hours), MAX_FORECAST_HOURS))

    if lat is None or lon is None:
        from app.services.drift_resolver import default_origin

        lat, lon = default_origin()

    # Mock/demo mode (dev only) - env var OR settings flag.
    if os.getenv(MOCK_ENV, "0") == "1" or settings.drift_mock:
        return _mock_forecast(lat, lon, when, hours)

    # Real forecast: reuse the Task 3.8 drift resolver.
    from app.services.drift_resolver import resolve_drift_prediction

    result = resolve_drift_prediction(
        lat,
        lon,
        when=when,
        hours=hours,
        openmeteo_client=openmeteo_client,
        cmems_client=cmems_client,
    )

    if not result.get("available"):
        result["spill_detection_id"] = spill_detection_id
        result["anomaly_id"] = anomaly_id
        result["confidence"] = {
            "score": 0.0,
            "data_quality": 0.0,
            "ensemble_spread": 0.0,
            "forecast_horizon": 0.0,
            "band": "low",
            "breakdown": "Forecast unavailable - no metocean data.",
        }
        return result

    # Attach provenance + confidence.
    result["spill_detection_id"] = spill_detection_id
    result["anomaly_id"] = anomaly_id
    result["confidence"] = _confidence(result, hours)
    return result
