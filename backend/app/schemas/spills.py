"""Pydantic schemas for spill detections (Task 5.1)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class SpillOut(BaseModel):
    id: int
    source: str | None = None
    sar_scene_id: int | None = None
    lat: float | None = None
    lon: float | None = None
    confidence: float | None = None
    area_m2: float | None = None
    detected_at: datetime | None = None
    status: str = "pending"