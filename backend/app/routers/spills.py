"""Spill detections API (Task 5.1): recent oil-slick footprints."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.security import require_operator
from ..db.models import SpillDetection
from ..db.session import get_db
from ..schemas.spills import SpillOut

router = APIRouter(
    prefix="/api/spills",
    tags=["spills"],
    dependencies=[Depends(require_operator)],
)
DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[SpillOut])
async def list_spills(db: DbSession, limit: int = 200) -> list[SpillOut]:
    """Most recent spill detections; centroid lat/lon from the footprint."""
    stmt = (
        select(
            SpillDetection,
            func.ST_X(func.ST_Centroid(SpillDetection.geometry)).label("lon"),
            func.ST_Y(func.ST_Centroid(SpillDetection.geometry)).label("lat"),
        )
        .order_by(SpillDetection.detected_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    return [
        SpillOut(
            id=r.SpillDetection.id,
            source=r.SpillDetection.source,
            sar_scene_id=r.SpillDetection.sar_scene_id,
            lat=float(r.lat) if r.lat is not None else None,
            lon=float(r.lon) if r.lon is not None else None,
            confidence=r.SpillDetection.confidence,
            area_m2=r.SpillDetection.area_m2,
            detected_at=r.SpillDetection.detected_at,
            status=r.SpillDetection.status,
        )
        for r in rows
    ]