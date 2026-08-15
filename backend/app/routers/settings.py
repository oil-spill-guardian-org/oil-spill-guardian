"""Settings API (Task 5.1): round-trip the tunable thresholds in ``app_settings``.

GET returns the effective values (persisted row merged over built-in
defaults); PUT upserts only the fields supplied. Both are operator-only.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.security import require_operator
from ..db.models import AppSetting
from ..db.session import get_db
from ..repositories.anomaly_repo import RULES_KEY
from ..schemas.settings import SettingsOut, SettingsUpdate
from ..services.anomaly_detector import ANOMALY_RULES
from ..services.confidence import ALERT_CONFIDENCE_CUTOFF_KEY, load_alert_cutoff
from ..services.replay import (
    REPLAY_PAUSED_KEY,
    REPLAY_SPEED_KEY,
    load_replay_paused,
    load_replay_speed,
)

router = APIRouter(
    prefix="/api/settings",
    tags=["settings"],
    dependencies=[Depends(require_operator)],
)
DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=SettingsOut)
async def get_settings(db: DbSession) -> SettingsOut:
    """Current anomaly rules + confidence cutoff (defaults when never persisted)."""
    row = await db.scalar(select(AppSetting).where(AppSetting.key == RULES_KEY))
    merged = dict(ANOMALY_RULES)
    if row is not None and isinstance(row.value, dict):
        for key, value in row.value.items():
            if key in merged:
                try:
                    merged[key] = float(value)
                except (TypeError, ValueError):
                    continue
    cutoff = await load_alert_cutoff(db)
    return SettingsOut(
        anomaly_rules=merged,
        confidence_cutoff=round(cutoff, 4),
        replay_speed=await load_replay_speed(db),
        replay_paused=await load_replay_paused(db),
    )


async def _upsert(db: AsyncSession, key: str, value) -> None:
    await db.execute(
        pg_insert(AppSetting)
        .values(key=key, value=value)
        .on_conflict_do_update(
            index_elements=[AppSetting.key],
            set_={"value": value, "updated_at": func.now()},
        )
    )
    await db.commit()


@router.put("", response_model=SettingsOut)
async def put_settings(body: SettingsUpdate, db: DbSession) -> SettingsOut:
    """Update the supplied thresholds and return the new effective values."""
    if body.anomaly_rules is not None:
        values = {str(k): float(v) for k, v in body.anomaly_rules.items()}
        await _upsert(db, RULES_KEY, values)
    if body.confidence_cutoff is not None:
        await _upsert(db, ALERT_CONFIDENCE_CUTOFF_KEY, body.confidence_cutoff)
    if body.replay_speed is not None:
        await _upsert(db, REPLAY_SPEED_KEY, body.replay_speed)
    if body.replay_paused is not None:
        await _upsert(db, REPLAY_PAUSED_KEY, body.replay_paused)
    return await get_settings(db)