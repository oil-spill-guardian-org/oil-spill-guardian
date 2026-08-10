"""Transparent confidence scoring for the AIS anomaly x SAR spill fusion.

The FUSION step combines two independent signals into one number:

    confidence = 0.4 * severity_norm
               + 0.4 * mask_confidence
               + 0.2 * (1 - normalized_distance)

* ``severity_norm``     - the AIS anomaly's severity, bucketed
  (low/med/high -> 0.33/0.66/1.0). "How suspicious was the vessel?"
* ``mask_confidence``   - how sure the SAR segmentation model was about the
  oil-slick mask (``spill_detections.confidence``, 0..1). "How sure are we it
  is oil at all?"
* ``normalized_distance`` - ``min(dist_m / 5000, 1.0)`` so a spill < 5 km from
  the anomaly keeps the full spatial budget. "How close is the oil to the ship?"

The formula is deliberately kept simple and explainable - every component is
surfaced by :func:`confidence_breakdown` so an operator (or a judge) can ask
"how did you get this number?" and get a complete answer.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AppSetting

# severity bucket mapping (low/med/high as documented in the fusion blueprint).
SEVERITY_NORM: dict[str, float] = {
    "low": 0.33,
    "med": 0.66,
    "medium": 0.66,
    "high": 1.0,
    "critical": 1.0,
}
# Distance (metres) at which the spatial term is fully spent.
DISTANCE_SCALE_M = 5000

# Weights of the three terms - kept as module constants so both the formula and
# the breakdown stay in one place.
WEIGHTS = {"severity_norm": 0.4, "mask_confidence": 0.4, "spatial": 0.2}

# Tunable alert threshold, stored in ``app_settings`` (Task 5.1 settings page).
ALERT_CONFIDENCE_CUTOFF_KEY = "ALERT_CONFIDENCE_CUTOFF"
DEFAULT_ALERT_CONFIDENCE_CUTOFF = 0.6


def severity_norm(severity: str | None) -> float:
    """Bucketed AIS severity signal: low/med/high -> 0.33/0.66/1.0.

    Unknown severities default to the conservative ``low`` bucket so a missing
    severity never inflates confidence.
    """
    return SEVERITY_NORM.get((severity or "").strip().lower(), SEVERITY_NORM["low"])


def normalized_distance(distance_m: float | None) -> float:
    """Spatial signal: ``min(dist_m / 5000, 1.0)`` (clamped to 0..1)."""
    if distance_m is None or distance_m < 0:
        return 0.0
    return min(distance_m / DISTANCE_SCALE_M, 1.0)


def _clamp01(value: float | None) -> float:
    if value is None:
        return 0.0
    return max(0.0, min(1.0, float(value)))


def compute_confidence(
    severity: str | None,
    mask_confidence: float | None,
    distance_m: float | None,
) -> float:
    """Fuse the three signals into a single 0..1 confidence score.

    ``mask_confidence`` should come from the SAR segmentation result; when a
    spill row already exists its ``spill_detections.confidence`` is that same
    value. The score is rounded to 4 decimals so stored alerts are stable.
    """
    terms = confidence_breakdown(severity, mask_confidence, distance_m)
    return round(terms["confidence"], 4)


def confidence_breakdown(
    severity: str | None,
    mask_confidence: float | None,
    distance_m: float | None,
) -> dict[str, Any]:
    """Every input and weighted term behind :func:`compute_confidence`.

    Response shape (transparency contract for the demo):

    .. code-block:: json

       {
         "confidence": 0.94,
         "severity_norm": 1.0,
         "mask_confidence": 0.9,
         "normalized_distance": 0.1,
         "spatial_score": 0.9,
         "weights": {"severity_norm": 0.4, "mask_confidence": 0.4, "spatial": 0.2}
       }
    """
    sev_score = severity_norm(severity)
    mask_score = _clamp01(mask_confidence)
    dist_norm = normalized_distance(distance_m)
    spatial_score = 1.0 - dist_norm

    confidence = (
        WEIGHTS["severity_norm"] * sev_score
        + WEIGHTS["mask_confidence"] * mask_score
        + WEIGHTS["spatial"] * spatial_score
    )
    return {
        "confidence": round(max(0.0, min(1.0, confidence)), 4),
        "severity_norm": sev_score,
        "mask_confidence": mask_score,
        "normalized_distance": dist_norm,
        "spatial_score": spatial_score,
        "weights": dict(WEIGHTS),
    }


def confidence_band(confidence: float) -> str:
    """Human label for a score, used on the alert tile (low/medium/high)."""
    if confidence >= 0.8:
        return "high"
    if confidence >= 0.6:
        return "medium"
    return "low"


def _cutoff_from_value(value: Any) -> float:
    """Extract the cutoff from an ``app_settings`` JSONB value.

    The value is stored either as a plain number (``0.6``) or as a bucket dict
    containing the key (``{"ALERT_CONFIDENCE_CUTOFF": 0.6}``) - support both.
    """
    if isinstance(value, dict):
        value = value.get(ALERT_CONFIDENCE_CUTOFF_KEY, DEFAULT_ALERT_CONFIDENCE_CUTOFF)
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return DEFAULT_ALERT_CONFIDENCE_CUTOFF
    return max(0.0, min(1.0, parsed))


async def load_alert_cutoff(session: AsyncSession) -> float:
    """Alert threshold from ``app_settings.ALERT_CONFIDENCE_CUTOFF``.

    Falls back to :data:`DEFAULT_ALERT_CONFIDENCE_CUTOFF` (0.6) when the row is
    missing or unparseable - the settings UI (Task 5.1) can tune it later.
    """
    row = await session.scalar(
        select(AppSetting).where(AppSetting.key == ALERT_CONFIDENCE_CUTOFF_KEY)
    )
    if row is None:
        return DEFAULT_ALERT_CONFIDENCE_CUTOFF
    return _cutoff_from_value(row.value)