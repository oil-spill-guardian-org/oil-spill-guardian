"""Vessel anomaly API (Task 2.2).

* ``GET /api/anomalies/run`` - triggers one ``run_pass()`` manually (debug /
  demo). Safe to call repeatedly: watermarks + dedup make it idempotent.
* ``GET /api/anomalies`` - recent anomalies for the dashboard.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import get_db
from ..repositories.anomaly_repo import AnomalyRepo
from ..schemas.anomaly import AnomalyOut, AnomalyRunReport
from ..services.anomaly_detector import AnomalyDetector

router = APIRouter(prefix="/api/anomalies", tags=["anomalies"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


def _to_out(row) -> AnomalyOut:
    return AnomalyOut(
        id=row.id,
        vessel_id=row.vessel_id,
        ais_pos_id=row.ais_pos_id,
        type=row.type,
        severity=row.severity or "",
        description=row.description,
        detected_at=row.detected_at,
        processed=row.processed,
        status=row.status,
    )


@router.get("/run", response_model=AnomalyRunReport)
async def run_anomaly_pass(db: DbSession) -> AnomalyRunReport:
    """Manually trigger one detection pass over the last 30 minutes."""
    report = await AnomalyDetector(session=db).run_pass()
    return AnomalyRunReport.model_validate(report)


@router.get("", response_model=list[AnomalyOut])
async def list_anomalies(db: DbSession, limit: int = 100) -> list[AnomalyOut]:
    """Most recent anomaly rows (open ones first)."""
    rows = await AnomalyRepo(db).list_recent(limit=limit)
    return [_to_out(row) for row in rows]