"""Imagery API - current best-available imagery (CDSE -> GIBS fallback).

Exposes the freshness resolver so the frontend always has a recent picture:

* ``GET /api/imagery/current`` - the *best* available imagery for the demo box
  (fresh CDSE Sentinel scene, else a GIBS daily true-color tile set).
  Add ``?bbox=w,s,e,n`` and/or ``?when=<iso>`` to override defaults.
* ``GET /api/imagery/latest`` - GIBS-only availability / freshness debug.
* ``GET /api/imagery/hybrid`` - composite layer list: fresh Sentinel-1 SAR
  (when within ``sensor_recent_window_hours``) + NASA browse + EUMETSAT
  geostationary backdrop. Each image normalized to ``acquisition_time`` +
  ``age_hours``.

Never 500s on an upstream failure: the resolver degrades to
``{"available": false}`` instead.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.services.imagery_resolver import (
    gibs_latest,
    parse_bbox,
    parse_when,
    resolve_current_imagery,
    resolve_hybrid_imagery,
)

router = APIRouter(prefix="/api/imagery", tags=["imagery"])


@router.get("/current")
def current_imagery(when: str | None = None, bbox: str | None = None) -> dict[str, Any]:
    """Best currently-available imagery for a region (CDSE first, GIBS fallback)."""
    box = None
    if bbox is not None:
        try:
            box = parse_bbox(bbox)
        except ValueError:
            raise HTTPException(status_code=400, detail="bbox must be 'west,south,east,north'")
    return resolve_current_imagery(parse_when(when), bbox=box)


@router.get("/latest")
def latest_imagery() -> dict[str, Any]:
    """GIBS-only freshness snapshot for the demo box (debug / probes)."""
    return gibs_latest()


@router.get("/hybrid")
def hybrid_imagery(
    when: str | None = None, bbox: str | None = None
) -> dict[str, Any]:
    """Hybrid imagery: fresh Sentinel-1 SAR (if any) + NASA browse + EUMETSAT backdrop.

    Returns an ``images`` list; each entry is normalized to
    ``acquisition_time`` (ISO-8601 UTC) and ``age_hours`` (hours since
    acquisition, relative to ``when``). Selection rules:

    * CDSE Sentinel-1 pass fresh (<= ``sensor_recent_window_hours``) -> SAR
      primary **plus** NASA browse.
    * No fresh SAR pass -> NASA GIBS/VIIRS browse only.
    * EUMETSAT geostationary conditions backdrop is always requested and
      included whenever available.

    See :func:`app.services.imagery_resolver.resolve_hybrid_imagery`.
    """
    box = None
    if bbox is not None:
        try:
            box = parse_bbox(bbox)
        except ValueError:
            raise HTTPException(status_code=400, detail="bbox must be 'west,south,east,north'")
    return resolve_hybrid_imagery(parse_when(when), bbox=box)
