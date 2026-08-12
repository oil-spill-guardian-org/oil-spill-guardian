"""Oil drift prediction API - Open-Meteo wind (keyless) + CMEMS currents/waves/SST.

Exposes the drift resolver so the frontend can forecast where a spill will
travel:

* ``GET /api/drift/prediction`` - an Euler-integrated oil-drift trajectory for
  an origin point, driven by Open-Meteo wind always, plus CMEMS currents/waves/SST
  when an API key is set (and free Open-Meteo marine waves/SST otherwise).

Never 500s on an upstream failure: the resolver degrades to ``available: false``
or a wind(+Stokes)-only prediction instead.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services.drift_resolver import parse_when, resolve_drift_prediction

router = APIRouter(prefix="/api/drift", tags=["drift"])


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


@router.get("/prediction")
def prediction(
    lat: str | None = Query(default=None, description="Spill origin latitude"),
    lon: str | None = Query(default=None, description="Spill origin longitude"),
    when: str | None = Query(default=None, description="ISO-8601 start time (default now)"),
    hours: int | None = Query(default=None, ge=1, le=168, description="Forecast length in hours"),
) -> dict[str, Any]:
    """Predicted oil-drift trajectory from an origin point."""
    origin = _coords(lat, lon)
    return resolve_drift_prediction(
        origin[0] if origin else None,
        origin[1] if origin else None,
        when=parse_when(when),
        hours=hours,
    )
