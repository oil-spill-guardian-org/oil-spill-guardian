"""Vessels API (Task 5.1): current state + position history (track)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.security import require_operator
from ..db.models import AisPosition, Vessel
from ..db.session import get_db
from ..schemas.vessels import PositionOut, VesselOut

router = APIRouter(
    prefix="/api/vessels",
    tags=["vessels"],
    dependencies=[Depends(require_operator)],
)
DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[VesselOut])
async def list_vessels(db: DbSession) -> list[VesselOut]:
    """One row per tracked vessel with the denormalized latest state."""
    stmt = select(
        Vessel,
        func.ST_X(Vessel.last_geom).label("lon"),
        func.ST_Y(Vessel.last_geom).label("lat"),
    ).order_by(Vessel.mmsi)
    rows = (await db.execute(stmt)).all()
    return [
        VesselOut(
            mmsi=r.Vessel.mmsi,
            name=r.Vessel.name,
            callsign=r.Vessel.callsign,
            ship_type=r.Vessel.ship_type,
            speed=r.Vessel.last_speed,
            course=r.Vessel.last_course,
            heading=r.Vessel.last_heading,
            lat=float(r.lat) if r.lat is not None else None,
            lon=float(r.lon) if r.lon is not None else None,
            last_seen_at=r.Vessel.last_seen_at,
        )
        for r in rows
    ]


@router.get("/{mmsi}/track", response_model=list[PositionOut])
async def vessel_track(db: DbSession, mmsi: int, limit: int = 500) -> list[PositionOut]:
    """Position history for one vessel, oldest first (feed for track lines)."""
    stmt = (
        select(
            AisPosition,
            func.ST_X(AisPosition.geom).label("lon"),
            func.ST_Y(AisPosition.geom).label("lat"),
        )
        .where(AisPosition.mmsi == mmsi)
        .order_by(AisPosition.recorded_at.asc(), AisPosition.id.asc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    return [
        PositionOut(
            lat=float(r.lat),
            lon=float(r.lon),
            speed=r.AisPosition.speed,
            course=r.AisPosition.course,
            heading=r.AisPosition.heading,
            recorded_at=r.AisPosition.recorded_at,
        )
        for r in rows
    ]