"""Alerts API (Task 4.1 / demo toast target)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.security import require_operator
from ..db.models import Alert, Anomaly, SpillDetection, Vessel
from ..db.session import get_db
from ..schemas.alerts import AlertOut, AlertStatusUpdate, LocationRef, VesselRef


router = APIRouter(prefix="/api/alerts", tags=["alerts"])
DbSession = Annotated[AsyncSession, Depends(get_db)]


async def _load_enriched(db: AsyncSession, alert_id: int) -> AlertOut:
    """Assemble the Section 12 enriched alert shape for one alert.

    Joins the linked vessel + spill detection (for confidence + SAR scene) and
    derives lat/lon straight off the alert's stored point so downstream demo
    screens (evidence modal) get a real location without extra round-trips.
    """
    row = (
        await db.execute(
            select(
                Alert.id,
                Alert.type,
                Alert.severity,
                Alert.status,
                Alert.mmsi,
                Alert.created_at,
                Vessel.name.label("vessel_name"),
                SpillDetection.confidence.label("spill_confidence"),
                SpillDetection.sar_scene_id,
                func.ST_Y(Alert.geom).label("lat"),  # type: ignore[attr-defined]
                func.ST_X(Alert.geom).label("lon"),  # type: ignore[attr-defined]
            )
            .outerjoin(Vessel, Vessel.mmsi == Alert.mmsi)
            .outerjoin(
                SpillDetection, SpillDetection.id == Alert.spill_detection_id
            )
            .where(Alert.id == alert_id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="alert not found")

    return AlertOut(
        id=row.id,
        vessel=VesselRef(mmsi=row.mmsi, name=row.vessel_name),
        anomaly_type=row.type,
        spill_confidence=(
            float(row.spill_confidence) if row.spill_confidence is not None else None
        ),
        severity=row.severity,
        location=LocationRef(
            lat=float(row.lat) if row.lat is not None else None,
            lon=float(row.lon) if row.lon is not None else None,
        ),
        sar_scene_id=row.sar_scene_id,
        created_at=row.created_at,
        status=row.status,
    )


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


@router.get("/{alert_id}", response_model=AlertOut)
async def get_alert(db: DbSession, alert_id: int) -> AlertOut:
    """Enriched alert detail (vessel + confidence + location + SAR scene) used
    by the 'View Evidence' demo modal before an operator acts on it."""
    return await _load_enriched(db, alert_id)


@router.patch("/{alert_id}", response_model=AlertOut)
async def patch_alert(
    db: DbSession, alert_id: int, body: AlertStatusUpdate
) -> AlertOut:
    """Transition an alert to ``acknowledged`` or ``dismissed``.

    Idempotent, server-authoritative: returns the enriched shape so the client
    can reconcile its local list with the new state and re-render everywhere.
    """
    alert = (
        await db.execute(select(Alert).where(Alert.id == alert_id))
    ).scalar_one_or_none()
    if alert is None:
        raise HTTPException(status_code=404, detail="alert not found")
    alert.status = body.status
    await db.commit()
    return await _load_enriched(db, alert_id)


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
