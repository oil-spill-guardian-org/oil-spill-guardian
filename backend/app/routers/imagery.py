"""Imagery API - current best-available imagery (CDSE -> GIBS fallback).

Exposes the freshness resolver so the frontend always has a recent picture:

* ``GET /api/imagery/current`` - the *best* available imagery for the demo box
  (fresh CDSE Sentinel scene, else a GIBS daily true-color tile set).
  Add ``?bbox=w,s,e,n`` and/or ``?when=<iso>`` to override defaults.
* ``GET /api/imagery/latest`` - GIBS-only availability / freshness debug.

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
