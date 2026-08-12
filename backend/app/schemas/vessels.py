"""Pydantic schemas for vessel endpoints (Task 5.1)."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class VesselOut(BaseModel):
    mmsi: int
    name: str | None = None
    callsign: str | None = None
    ship_type: int | None = None
    speed: float | None = None
    course: float | None = None
    heading: float | None = None
    lat: float | None = None
    lon: float | None = None
    last_seen_at: datetime | None = None


class PositionOut(BaseModel):
    lat: float
    lon: float
    speed: float | None = None
    course: float | None = None
    heading: float | None = None
    recorded_at: datetime | None = None