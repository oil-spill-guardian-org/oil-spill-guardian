"""Alerts API (Task 4.1 / demo toast target)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.security import require_operator
from ..db.models import Alert, Anomaly, SpillDetection, Vessel
from ..db.session import get_db


router = APIRouter(prefix="/api/alerts", tags=["alerts"])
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
