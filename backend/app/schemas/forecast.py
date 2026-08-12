"""Pydantic schemas for the drift forecast (Task 3.9)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ForecastPoint(BaseModel):
    """A single forecast point along the predicted trajectory."""

    time: str
    lat: float
    lon: float
    wind_knots: float = 0.0
    current_knots: float = 0.0
    stokes_knots: float = 0.0
    drift_knots: float = 0.0
    wave_height_m: float | None = None
    sst_c: float | None = None


class ForecastRibbon(BaseModel):
    """Cross-wind uncertainty ribbon (left/right polylines)."""

    left: list[list[float]] = []
    right: list[list[float]] = []
    final_halfwidth_km: float = 0.0
    note: str = ""


class ForecastSummary(BaseModel):
    """Summary statistics for a forecast."""

    total_drift_km: float = 0.0
    final_displacement_km: float = 0.0
    bearing_deg: float = 0.0
    final_position: dict[str, float] = {}
    dominant_driver: str = "unknown"
    max_drift_speed_knots: float = 0.0


class ForecastConfidence(BaseModel):
    """Confidence/probability breakdown for the forecast."""

    score: float = Field(ge=0.0, le=1.0, description="Overall confidence 0..1")
    data_quality: float = Field(ge=0.0, le=1.0)
    ensemble_spread: float = Field(ge=0.0, le=1.0)
    forecast_horizon: float = Field(ge=0.0, le=1.0)
    band: str = "medium"
    breakdown: str = ""


class ForecastOut(BaseModel):
    """Top-level forecast response."""

    source: str = "forecast"
    provider: str = "Oil Spill Guardian drift forecast model"
    model: str = (
        "Euler(1h) surface drift = wind(coeff) + CMEMS current + wave Stokes; "
        "confidence = f(data_quality, ensemble_spread, forecast_horizon)"
    )
    available: bool = False
    note: str = ""

    # Inputs
    spill_detection_id: int | None = None
    anomaly_id: int | None = None
    origin: dict[str, float] = {}
    forecast_hours: int = 48
    generated_at: str = ""

    # Metocean sources used
    sources: dict[str, str] = {}
    coefficients: dict[str, float] = {}

    # Forecast outputs
    trajectory: list[dict[str, Any]] = []
    ribbon: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    confidence: dict[str, Any] = {}