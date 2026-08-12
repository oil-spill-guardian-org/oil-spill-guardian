"""EUMETSAT conditions API - coarse (~2-4 km) quasi-live backdrop layer.

Exposes the EUMETSAT conditions resolver so the frontend always has a recent
conditions overlay for the Indian Ocean region:

* ``GET /api/eumetsat/conditions`` - the latest available conditions image for
  the demo box (or an explicit ``bbox``).

Never 500s on an upstream failure: the resolver degrades to
``{"available": false}`` instead.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import require_operator
from app.services.eumetsat_resolver import (
    parse_when,
    resolve_eumetsat_conditions,
)

router = APIRouter(
    prefix="/api/eumetsat",
    tags=["eumetsat"],
    dependencies=[Depends(require_operator)],
)


@router.get("/conditions")
def conditions(when: str | None = None, bbox: str | None = None) -> dict[str, Any]:
    """Latest EUMETSAT conditions for a region (or the demo box)."""
    box = None
    if bbox is not None:
        try:
            parts = [float(x) for x in bbox.split(",")]
            if len(parts) != 4:
                raise ValueError
            box = (parts[0], parts[1], parts[2], parts[3])
        except ValueError:
            raise HTTPException(status_code=400, detail="bbox must be 'west,south,east,north'")
    return resolve_eumetsat_conditions(parse_when(when), bbox=box)
