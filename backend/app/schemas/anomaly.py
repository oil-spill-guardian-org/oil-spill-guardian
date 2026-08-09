"""Pydantic schemas for the anomaly rule engine (Task 2.2).

* ``AnomalyThresholds``: validated view over the tunable ``ANOMALY_RULES`` dict
  so the frontend (Task 5.1 Settings page) gets typed access. Missing keys fall
  back to the built-in defaults.
* ``AnomalyOut`` / ``AnomalyRunReport``: serialize a detected anomaly and the
  outcome of one ``run_pass()``.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

# Constants (rule defaults, allowed types) live in the detector service - the
# single source of truth - and are re-exported here for API consumers.
from ..services.anomaly_detector import ANOMALY_RULES, ANOMALY_TYPES

__all__ = [
    "ANOMALY_RULES",
    "ANOMALY_TYPES",
    "AnomalyOut",
    "AnomalyRunReport",
    "AnomalyThresholds",
]


class AnomalyThresholds(BaseModel):
    """Validated threshold view used by the run endpoint / settings page."""

    stop_speed_kn: float = ANOMALY_RULES["stop_speed_kn"]
    sudden_stop_min_prior_speed_kn: float = ANOMALY_RULES[
        "sudden_stop_min_prior_speed_kn"
    ]
    speed_drop_fraction: float = ANOMALY_RULES["speed_drop_fraction"]
    speed_drop_window_min: float = ANOMALY_RULES["speed_drop_window_min"]
    speed_drop_min_speed_kn: float = ANOMALY_RULES["speed_drop_min_speed_kn"]
    heading_change_deg: float = ANOMALY_RULES["heading_change_deg"]
    heading_change_window_min: float = ANOMALY_RULES["heading_change_window_min"]
    heading_change_min_speed_kn: float = ANOMALY_RULES["heading_change_min_speed_kn"]
    gone_dark_gap_min: float = ANOMALY_RULES["gone_dark_gap_min"]
    gone_dark_offset_km: float = ANOMALY_RULES["gone_dark_offset_km"]
    dedup_cooldown_min: float = ANOMALY_RULES["dedup_cooldown_min"]


class AnomalyOut(BaseModel):
    """A detected anomaly row, ready for a JSON response / the frontend."""

    id: int
    vessel_id: int | None = None
    ais_pos_id: int | None = None
    type: str
    severity: str = ""
    description: str | None = None
    lat: float | None = None
    lon: float | None = None
    detected_at: datetime | None = None
    processed: bool = False
    status: str = "open"


class AnomalyRunReport(BaseModel):
    """Summary of one ``run_pass()`` execution."""

    vessels_scanned: int = 0
    positions_processed: int = 0
    detected: list[AnomalyOut] = []
    duplicates_suppressed: int = 0