"""Tests for the FUSION step (Task 4.1): confidence formula + alert creation.

Two layers:

* **Unit tests** (no DB) - pin the transparent confidence formula exactly as
  documented (``0.4 * severity_norm + 0.4 * mask_confidence + 0.2 * (1 - d)``).
* **Integration tests** (live PostGIS, same pattern as ``test_correlation_sql``)
  - seed a fake anomaly + a fake nearby SAR spill and prove the pipeline inserts
  an ``alerts`` row with the expected confidence band, marks the anomaly
  processed, and never raises a duplicate alert for the same anomaly.

The DB tests run inside one transaction and roll back, so the shared dev
database is left clean. A dedicated ``NullPool`` engine gives every test a fresh
physical connection (avoids asyncpg pooled-connection reuse errors).
"""
from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

# ---- layout bootstrap compatible with the other backend tests ----------------
BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.config import settings
from app.db.models import Alert, Anomaly
from app.services import confidence as conf
from app.services.correlation import (
    FusionOutcome,
    process_unprocessed_anomalies,
    run_fusion_step,
)

# ----------------------------- unit tests -------------------------------------


def test_severity_norm_buckets():
    assert conf.severity_norm("low") == pytest.approx(0.33)
    assert conf.severity_norm("med") == pytest.approx(0.66)
    assert conf.severity_norm("medium") == pytest.approx(0.66)  # detector uses "medium"
    assert conf.severity_norm("high") == pytest.approx(1.0)
    assert conf.severity_norm("critical") == pytest.approx(1.0)
    assert conf.severity_norm(None) == pytest.approx(0.33)  # unknown -> low bucket
    assert conf.severity_norm("bogus") == pytest.approx(0.33)


def test_normalized_distance_clamped_to_unit():
    assert conf.normalized_distance(0) == 0.0
    assert conf.normalized_distance(2500) == pytest.approx(0.5)
    assert conf.normalized_distance(5000) == pytest.approx(1.0)
    assert conf.normalized_distance(15000) == pytest.approx(1.0)  # clamp
    assert conf.normalized_distance(None) == 0.0


def test_compute_confidence_perfect_score_is_one():
    # high severity (1.0) + sure mask (1.0) + zero distance (1.0)
    assert conf.compute_confidence("high", 1.0, 0) == pytest.approx(1.0)


def test_compute_confidence_spatial_budget_spent():
    # high (1.0), terrible mask (0.0), spill at the 5 km edge (0 spatial budget)
    assert conf.compute_confidence("high", 0.0, 5000) == pytest.approx(0.4)


def test_compute_confidence_spec_example():
    # The exact demo scenario: high anomaly, 0.9 mask, ~500 m spill.
    score = conf.compute_confidence("high", 0.9, 500)
    expected = 0.4 * 1.0 + 0.4 * 0.9 + 0.2 * (1.0 - min(500 / 5000, 1.0))
    assert score == pytest.approx(expected)


def test_confidence_breakdown_is_transparent():
    detail = conf.confidence_breakdown("high", 0.9, 500)
    assert set(detail) >= {"confidence", "severity_norm", "mask_confidence",
                           "normalized_distance", "spatial_score", "weights"}
    assert detail["weights"] == {"severity_norm": 0.4, "mask_confidence": 0.4,
                                 "spatial": 0.2}
    assert detail["confidence"] == pytest.approx(conf.compute_confidence("high", 0.9, 500))


def test_confidence_band_labels():
    assert conf.confidence_band(0.95) == "high"
    assert conf.confidence_band(0.7) == "medium"
    assert conf.confidence_band(0.3) == "low"


def test_cutoff_from_value_variants():
    assert conf._cutoff_from_value(0.75) == pytest.approx(0.75)
    assert conf._cutoff_from_value({"ALERT_CONFIDENCE_CUTOFF": 0.75}) == pytest.approx(0.75)
    assert conf._cutoff_from_value({"other": 1.0}) == pytest.approx(conf.DEFAULT_ALERT_CONFIDENCE_CUTOFF)
    assert conf._cutoff_from_value(None) == pytest.approx(conf.DEFAULT_ALERT_CONFIDENCE_CUTOFF)
    assert conf._cutoff_from_value("oops") == pytest.approx(conf.DEFAULT_ALERT_CONFIDENCE_CUTOFF)


# --------------------------- integration setup ---------------------------------

_test_engine = create_async_engine(settings.database_url, poolclass=NullPool, future=True)
TestSession = async_sessionmaker(_test_engine, class_=AsyncSession, expire_on_commit=False)

# Mumbai demo box anchor (lon, lat) in degrees.
LON, LAT = 72.8, 19.0

# ~500 m north expressed as latitude degrees (1 deg lat ~= 111,320 m).
DEG_PER_KM = 1.0 / 111.320
CLOSE_CENTER_LAT = LAT + 0.5 * DEG_PER_KM
BUFFER_DEG = 0.001  # ~110 m half-width footprint: spacing drives ST_DWithin


async def _insert_anomaly(session, detected_at, severity: str = "high") -> int:
    return await session.scalar(
        text(
            "INSERT INTO anomalies (vessel_id, type, severity, geom, detected_at, processed, status) "
            "VALUES (NULL, 'drifting', :severity, "
            "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), :detected_at, false, 'open') "
            "RETURNING id"
        ),
        {"severity": severity, "lon": LON, "lat": LAT,
         "detected_at": detected_at},
    )


async def _insert_scene(session, sensed_at) -> int:
    return await session.scalar(
        text(
            "INSERT INTO sar_scenes (scene_id, platform, sensor, footprint, sensed_at, cloud_cover) "
            "VALUES (:scene_id, 'S1A', 'IW', "
            "ST_Buffer(ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), 0.5), :sensed_at, 0.1) "
            "RETURNING id"
        ),
        {"scene_id": "SCN_" + uuid4().hex, "lon": LON, "lat": LAT, "sensed_at": sensed_at},
    )


async def _insert_spill(session, scene_id, confidence: float = 0.9) -> int:
    return await session.scalar(
        text(
            "INSERT INTO spill_detections (sar_scene_id, source, geometry, confidence, area_m2, detected_at, status) "
            "VALUES (:scene_id, 'sar', "
            "ST_Buffer(ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), :buf), "
            ":confidence, 500000, :detected_at, 'pending') "
            "RETURNING id"
        ),
        {
            "scene_id": scene_id,
            "lon": LON,
            "lat": CLOSE_CENTER_LAT,
            "buf": BUFFER_DEG,
            "confidence": confidence,
            "detected_at": datetime.now(UTC),
        },
    )


async def _load_anomaly(session, anomaly_id: int) -> Anomaly:
    return await session.get(Anomaly, anomaly_id)


async def _count_alerts(session, anomaly_id: int) -> int:
    return await session.scalar(
        select(func.count())
        .select_from(Alert)
        .where(Alert.anomaly_id == anomaly_id)
    )


# ------------------------- integration: happy path -------------------------------

async def test_fusion_creates_alert_with_expected_confidence_band():
    detected_at = datetime.now(UTC)
    async with TestSession() as session:
        await session.begin()
        try:
            anomaly_id = await _insert_anomaly(session, detected_at, severity="high")
            scene_id = await _insert_scene(session, detected_at)
            spill_id = await _insert_spill(session, scene_id, confidence=0.9)

            outcome = await run_fusion_step(session, await _load_anomaly(session, anomaly_id))

            assert isinstance(outcome, FusionOutcome)
            assert outcome.matched is True
            assert outcome.reason == "correlated"
            assert outcome.alert_created is True
            assert outcome.confidence is not None
            # high(1.0) + 0.9 mask + ~500 m spill -> 0.94; assert a sane band.
            assert 0.85 <= outcome.confidence <= 0.95
            assert outcome.confidence >= outcome.cutoff  # clears the default 0.6
            assert outcome.spill_id == spill_id
            assert outcome.scene_id == scene_id

            alert = await session.scalar(select(Alert).where(Alert.anomaly_id == anomaly_id))
            assert alert is not None
            assert alert.id == outcome.alert_id
            assert alert.anomaly_id == anomaly_id
            assert alert.spill_detection_id == spill_id
            assert alert.type == "spill"

            anomaly = await _load_anomaly(session, anomaly_id)
            assert anomaly.processed is True  # processed flag: handled anomaly
            assert outcome.processed is True
        finally:
            await session.rollback()


async def test_fusion_no_duplicate_alert_for_same_anomaly():
    detected_at = datetime.now(UTC)
    async with TestSession() as session:
        await session.begin()
        try:
            anomaly_id = await _insert_anomaly(session, detected_at, severity="high")
            scene_id = await _insert_scene(session, detected_at)
            await _insert_spill(session, scene_id, confidence=0.9)
            anomaly = await _load_anomaly(session, anomaly_id)

            first = await run_fusion_step(session, anomaly)
            second = await run_fusion_step(session, anomaly)

            assert first.alert_created is True
            assert second.alert_created is False  # idempotency guard kicked in
            assert await _count_alerts(session, anomaly_id) == 1
            assert outcome_is_processed(first) and outcome_is_processed(second)
        finally:
            await session.rollback()


async def test_fusion_graceful_skip_no_scene_marks_processed():
    detected_at = datetime.now(UTC)
    async with TestSession() as session:
        await session.begin()
        try:
            # No SAR scene at all for this anomaly.
            anomaly_id = await _insert_anomaly(session, detected_at, severity="high")
            outcome = await run_fusion_step(session, await _load_anomaly(session, anomaly_id))

            assert outcome.reason == "no_scene"
            assert outcome.matched is False
            assert outcome.alert_created is False
            # "no scene -> log, mark processed, no crash" contract.
            assert outcome.processed is True
            anomaly = await _load_anomaly(session, anomaly_id)
            assert anomaly.processed is True
            assert await _count_alerts(session, anomaly_id) == 0
        finally:
            await session.rollback()


async def test_fusion_graceful_skip_no_correlation_marks_processed():
    detected_at = datetime.now(UTC)
    async with TestSession() as session:
        await session.begin()
        try:
            # A scene exists but no spill polygon is near the anomaly (spill is
            # ~50 km away, outside the 5 km correlation radius).
            anomaly_id = await _insert_anomaly(session, detected_at, severity="high")
            scene_id = await _insert_scene(session, detected_at)
            far_lat = LAT + 50.0 * DEG_PER_KM
            await session.execute(
                text(
                    "INSERT INTO spill_detections (sar_scene_id, source, geometry, confidence, detected_at, status) "
                    "VALUES (:scene_id, 'sar', "
                    "ST_Buffer(ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), :buf), "
                    "0.9, :detected_at, 'pending')"
                ),
                {"scene_id": scene_id, "lon": LON, "lat": far_lat, "buf": BUFFER_DEG,
                 "detected_at": detected_at},
            )
            outcome = await run_fusion_step(session, await _load_anomaly(session, anomaly_id))

            assert outcome.reason == "no_correlation"
            assert outcome.alert_created is False
            assert outcome.processed is True
            anomaly = await _load_anomaly(session, anomaly_id)
            assert anomaly.processed is True
        finally:
            await session.rollback()


async def test_fusion_below_cutoff_creates_no_alert_but_marks_processed():
    detected_at = datetime.now(UTC)
    async with TestSession() as session:
        await session.begin()
        try:
            anomaly_id = await _insert_anomaly(session, detected_at, severity="low")
            scene_id = await _insert_scene(session, detected_at)
            await _insert_spill(session, scene_id, confidence=0.1)

            outcome = await run_fusion_step(session, await _load_anomaly(session, anomaly_id))

            assert outcome.matched is True
            assert outcome.confidence is not None
            assert outcome.confidence < conf.DEFAULT_ALERT_CONFIDENCE_CUTOFF
            assert outcome.alert_created is False
            assert outcome.processed is True
            anomaly = await _load_anomaly(session, anomaly_id)
            assert anomaly.processed is True
            assert await _count_alerts(session, anomaly_id) == 0
        finally:
            await session.rollback()


async def test_process_unprocessed_anomalies_batch_marks_all_processed():
    detected_at = datetime.now(UTC)
    async with TestSession() as session:
        await session.begin()
        try:
            with_scene = await _insert_anomaly(session, detected_at, severity="high")
            scene_id = await _insert_scene(session, detected_at)
            await _insert_spill(session, scene_id, confidence=0.9)
            no_scene = await _insert_anomaly(session, detected_at, severity="medium")

            outcomes = await process_unprocessed_anomalies(session, commit=False)

            by_id = {o.anomaly_id: o for o in outcomes}
            assert by_id[with_scene].alert_created is True
            assert by_id[no_scene].reason == "no_scene"
            assert by_id[no_scene].processed is True

            remaining = await session.scalar(
                select(func.count())
                .select_from(Anomaly)
                .where(Anomaly.processed == False)
            )
            assert remaining == 0  # every handled anomaly flipped, incl. skips
            assert await _count_alerts(session, with_scene) == 1
        finally:
            await session.rollback()


def outcome_is_processed(outcome: FusionOutcome) -> bool:
    return outcome.processed is True