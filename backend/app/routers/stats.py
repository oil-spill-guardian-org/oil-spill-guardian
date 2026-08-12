"""Statistics API (Task 5.2): GET /api/stats - all the charts in one call."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import settings
from ..core.security import require_operator
from ..db.session import get_db
from ..schemas.stats import (
    DayCount,
    HistogramBin,
    RegionCount,
    SeverityCount,
    StatsOut,
)
from ..services import stats_service

router = APIRouter(
    prefix="/api/stats",
    tags=["stats"],
    dependencies=[Depends(require_operator)],
)
DbSession = Annotated[AsyncSession, Depends(get_db)]


def _demo_bbox() -> tuple[float, float, float, float]:
    """The app demo box: ``cors`` config stores it as South,West,North,East."""
    s, w, n, e = (float(x) for x in settings.ais_bbox.split(","))
    return (w, s, e, n)


@router.get("", response_model=StatsOut)
async def get_stats(db: DbSession) -> StatsOut:
    """Aggregate stats for the Statistics page (last 14 days / demo box)."""
    return StatsOut(
        anomalies_per_day=[
            DayCount(**row)
            for row in await stats_service.anomalies_per_day(db)
        ],
        spills_by_region=[
            RegionCount(**row)
            for row in await stats_service.spills_by_region(db, _demo_bbox())
        ],
        confidence_histogram=[
            HistogramBin(**row)
            for row in await stats_service.confidence_histogram(db)
        ],
        alerts_by_severity=[
            SeverityCount(**row)
            for row in await stats_service.alerts_by_severity(db)
        ],
    )