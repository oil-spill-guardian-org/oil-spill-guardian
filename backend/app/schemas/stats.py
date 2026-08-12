"""Pydantic schemas for GET /api/stats (Task 5.2) - the Statistics page payload."""
from __future__ import annotations

from pydantic import BaseModel


class DayCount(BaseModel):
    date: str
    count: int


class RegionCount(BaseModel):
    region: str
    count: int


class HistogramBin(BaseModel):
    bin: str
    count: int


class SeverityCount(BaseModel):
    severity: str | None = None
    count: int


class StatsOut(BaseModel):
    anomalies_per_day: list[DayCount]
    spills_by_region: list[RegionCount]
    confidence_histogram: list[HistogramBin]
    alerts_by_severity: list[SeverityCount]