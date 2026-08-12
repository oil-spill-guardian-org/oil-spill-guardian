"""Pydantic schemas for the alerts API (Task 5.1).

``AlertOut`` follows the Section 12 contract
(``id, vessel{mmsi,name}, anomaly_type, spill_confidence, severity,
location{lat,lon}, sar_scene_id, created_at, status``). The list routes keep
their existing lightweight shape (live frontend contract); the enriched shape
is produced for status transitions via ``PATCH``.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AlertStatusUpdate(BaseModel):
    status: Literal["acknowledged", "dismissed"]


class VesselRef(BaseModel):
    mmsi: int | None = None
    name: str | None = None


class LocationRef(BaseModel):
    lat: float | None = None
    lon: float | None = None


class AlertOut(BaseModel):
    id: int
    vessel: VesselRef | None = None
    anomaly_type: str | None = None
    spill_confidence: float | None = None
    severity: str | None = None
    location: LocationRef | None = None
    sar_scene_id: int | None = None
    created_at: datetime | None = None
    status: str