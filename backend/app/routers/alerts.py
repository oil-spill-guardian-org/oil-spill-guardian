"""Alerts API (Task 4.1 / demo toast target; Task 5.1 adds PATCH + auth)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.security import require_operator
from ..db.models import Alert, Anomaly, SpillDetection, Vessel
from ..db.session import get_db
from ..schemas.alerts import AlertOut, AlertStatusUpdate, LocationRef, VesselRef

router = APIRouter(
    prefix="/api/alerts",
    tags=["alerts"],
    dependencies=[Depends(require_operator)],
)
DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.get("")
async def list_alerts(db: DbSession, limit: int = 50):
    rows = (
        await db.execute(
            select(Alert).order_by(Alert.created_at.desc()).limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "type": r.type,
            "severity": r.severity,
            "title": r.title,
            "message": r.message,
            "status": r.status,
            "mmsi": r.mmsi,
            "anomaly_id": r.anomaly_id,
            "spill_detection_id": r.spill_detection_id,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.get("/open")
async def list_open_alerts(db: DbSession, limit: int = 50):
    rows = (
        await db.execute(
            select(Alert)
            .where(Alert.status == "open")
            .order_by(Alert.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": r.id,
            "type": r.type,
            "severity": r.severity,
            "title": r.title,
            "message": r.message,
            "status": r.status,
            "mmsi": r.mmsi,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


async def _alert_detail(db: AsyncSession, alert: Alert) -> AlertOut:
    """Enriched Section-12 shape: linked vessel, anomaly type, spill meta."""
    vessel = None
    if alert.mmsi is not None:
        row = await db.get(Vessel, alert.mmsi)
        if row is not None:
            vessel = VesselRef(mmsi=row.mmsi, name=row.name)
    anomaly_type = None
    if alert.anomaly_id is not None:
        anomaly_type = await db.scalar(
            select(Anomaly.type).where(Anomaly.id == alert.anomaly_id)
        )
    spill_confidence = None
    sar_scene_id = None
    if alert.spill_detection_id is not None:
        spill = await db.get(SpillDetection, alert.spill_detection_id)
        if spill is not None:
            spill_confidence = spill.confidence
            sar_scene_id = spill.sar_scene_id
    location = None
    if alert.geom is not None:
        point = (
            await db.execute(
                select(func.ST_X(Alert.geom), func.ST_Y(Alert.geom)).where(
                    Alert.id == alert.id
                )
            )
        ).one_or_none()
        if point is not None:
            location = LocationRef(lat=float(point[1]), lon=float(point[0]))
    return AlertOut(
        id=alert.id,
        vessel=vessel,
        anomaly_type=anomaly_type,
        spill_confidence=spill_confidence,
        severity=alert.severity,
        location=location,
        sar_scene_id=sar_scene_id,
        created_at=alert.created_at,
        status=alert.status,
    )


@router.patch("/{alert_id}", response_model=AlertOut)
async def update_alert(db: DbSession, alert_id: int, body: AlertStatusUpdate) -> AlertOut:
    """Transition an alert: ``open`` -> ``acknowledged``/``dismissed``."""
    alert = await db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="alert not found")
    alert.status = body.status
    await db.commit()
    await db.refresh(alert)
    return await _alert_detail(db, alert)
