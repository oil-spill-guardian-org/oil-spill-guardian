"""Drift forecast API (Task 3.9).

* ``GET /api/forecast`` - predicted slick trajectory for the next 24-72 hours
  from a spill origin, combining AIS detection location with metocean data
  (Open-Meteo wind + CMEMS currents/waves/SST when available).

Never 500s: the resolver degrades to ``available: false`` or a clearly-labelled
mock/demo mode (``DRIFT_MOCK=1``).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services.drift_resolver import parse_when
from app.services.forecast import resolve_forecast

router = APIRouter(prefix="/api/forecast", tags=["forecast"])


def _coords(lat: str | None, lon: str | None) -> tuple[float, float] | None:
    """Parse + validate optional ``lat``/``lon`` query params."""
    if lat is None and lon is None:
        return None
    try:
        flt = (float(lat), float(lon)) if lat is not None and lon is not None else None
    except (TypeError, ValueError):
        flt = None
    if flt is None or not (-90.0 <= flt[0] <= 90.0) or not (-180.0 <= flt[1] <= 180.0):
        raise HTTPException(status_code=400, detail="lat and lon must both be valid degrees")
    return flt


@router.get("")
def forecast(
    lat: str | None = Query(default=None, description="Spill origin latitude"),
    lon: str | None = Query(default=None, description="Spill origin longitude"),
    when: str | None = Query(default=None, description="ISO-8601 start time (default now)"),
    hours: int | None = Query(default=None, ge=1, le=72, description="Forecast length in hours (24-72)"),
    spill_detection_id: int | None = Query(default=None, description="Optional spill detection row id"),
    anomaly_id: int | None = Query(default=None, description="Optional anomaly row id"),
) -> dict[str, Any]:
    """Predicted slick trajectory for the next 24-72 hours."""
    origin = _coords(lat, lon)
    return resolve_forecast(
        origin[0] if origin else None,
        origin[1] if origin else None,
        when=parse_when(when),
        hours=hours,
        spill_detection_id=spill_detection_id,
        anomaly_id=anomaly_id,
    )