"""Pydantic schemas for the settings round-trip (Task 5.1).

The GET response mirrors what the ruler/threshold consumers read from
``app_settings`` (anomaly rules + confidence cutoff). PUT merges only the
fields the caller supplies.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class SettingsOut(BaseModel):
    anomaly_rules: dict[str, float]
    confidence_cutoff: float


class SettingsUpdate(BaseModel):
    anomaly_rules: dict[str, float] | None = None
    confidence_cutoff: float | None = Field(default=None, ge=0.0, le=1.0)