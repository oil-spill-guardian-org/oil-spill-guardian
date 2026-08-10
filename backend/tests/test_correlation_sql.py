"""Tests for the anomaly <-> SAR spill correlation SQL (Task 1.2).

These run against the live PostGIS docker container (``guardian_postgres``).

Each test runs on a dedicated engine with ``NullPool`` so every test gets a
*fresh* physical connection (avoids asyncpg "another operation is in progress"
from pooled-connection reuse), then rolls the transaction back so the shared
dev database is left clean.

Proves the two acceptance cases:
  * anomaly + spill ~500 m apart  -> MUST match  (within 5 km)
  * anomaly + spill ~50 km apart  -> MUST NOT match (rejected)
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

HAVE_ASYNC_PG = False
SKIP_DB = False  # set True to skip PostGIS integration tests

# pytestmark = pytest.mark.skipif(SKIP_DB, reason="requires live PostGIS docker container")
try:
    import asyncpg  # noqa: F401
    HAVE_ASYNC_PG = True
except ImportError:
    pass

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool  # noqa: E402

from app.config import settings  # noqa: E402
from app.gis.correlation_engine import (  # noqa: E402
    CORRELATION_RADIUS_M,
    correlate_anomaly,
)

# Dedicated test engine: NullPool -> fresh physical connection per test.
_test_engine = create_async_engine(settings.database_url, poolclass=NullPool, future=True)
TestSession = async_sessionmaker(_test_engine, class_=AsyncSession, expire_on_commit=False)

# Mumbai demo box anchor (lon, lat) in degrees.
LON, LAT = 72.8, 19.0

# ~500 m / 50 km expressed as latitude degrees (1 deg lat ~= 111,320 m).
DEG_PER_KM = 1.0 / 111.320
CLOSE_CENTER_LAT = LAT + 0.5 * DEG_PER_KM   # ~500 m north of the anomaly
FAR_CENTER_LAT = LAT + 50.0 * DEG_PER_KM    # ~50 km north of the anomaly

# Small polygon footprint (~110 m half-width) so spacing, not footprint, drives
# the ST_DWithin result.
BUFFER_DEG = 0.001


async def _insert_anomaly(session, detected_at: datetime) -> int:
    """Insert an anomaly at (LON, LAT) and return its id."""
    return await session.scalar(
        text(
            "INSERT INTO anomalies (vessel_id, type, severity, geom, detected_at, processed, status) "
            "VALUES (NULL, 'drifting', 'high', "
            "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), :detected_at, false, 'open') "
            "RETURNING id"
        ),
        {"lon": LON, "lat": LAT, "detected_at": detected_at},
    )


async def _insert_scene(session, sensed_at: datetime) -> int:
    """Insert a SAR scene centred on the anchor and return its id."""
    return await session.scalar(
        text(
            "INSERT INTO sar_scenes (scene_id, platform, sensor, footprint, sensed_at, cloud_cover) "
            "VALUES (:scene_id, 'S1A', 'IW', "
            "ST_Buffer(ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), 0.5), :sensed_at, 0.1) "
            "RETURNING id"
        ),
        {"scene_id": "SCN_" + uuid4().hex, "lon": LON, "lat": LAT, "sensed_at": sensed_at},
    )


async def _insert_spill(session, scene_id: int, center_lat: float, detected_at: datetime) -> int:
    """Insert a spill polygon centred at (LON, center_lat) and return its id."""
    return await session.scalar(
        text(
            "INSERT INTO spill_detections (sar_scene_id, source, geometry, confidence, area_m2, detected_at, status) "
            "VALUES (:scene_id, 'sar', "
            "ST_Buffer(ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), :buf), "
            "0.9, 500000, :detected_at, 'pending') "
            "RETURNING id"
        ),
        {
            "scene_id": scene_id,
            "lon": LON,
            "lat": center_lat,
            "buf": BUFFER_DEG,
            "detected_at": detected_at,
        },
    )


async def test_close_spill_within_5km_matches():
    """An anomaly + spill ~500 m apart (well inside 5 km) MUST correlate."""
    detected_at = datetime.now(timezone.utc)
    async with TestSession() as session:
        await session.begin()
        try:
            anomaly_id = await _insert_anomaly(session, detected_at)
            scene_id = await _insert_scene(session, detected_at)
            spill_id = await _insert_spill(session, scene_id, CLOSE_CENTER_LAT, detected_at)

            matches = await correlate_anomaly(session, anomaly_id)
            match_ids = {row["spill_id"] for row in matches}

            assert spill_id in match_ids, "500 m spill should have been correlated"
            hit = next(row for row in matches if row["spill_id"] == spill_id)
            assert hit["distance_m"] < CORRELATION_RADIUS_M
        finally:
            await session.rollback()


async def test_far_spill_50km_rejected():
    """An anomaly + spill ~50 km apart MUST NOT correlate (outside 5 km)."""
    detected_at = datetime.now(timezone.utc)
    async with TestSession() as session:
        await session.begin()
        try:
            anomaly_id = await _insert_anomaly(session, detected_at)
            scene_id = await _insert_scene(session, detected_at)
            far_spill_id = await _insert_spill(session, scene_id, FAR_CENTER_LAT, detected_at)

            matches = await correlate_anomaly(session, anomaly_id)
            match_ids = {row["spill_id"] for row in matches}

            assert far_spill_id not in match_ids, "50 km spill must NOT be correlated"
        finally:
            await session.rollback()


async def test_close_selected_and_far_rejected_together():
    """With one anomaly near two spills, only the close one is returned."""
    detected_at = datetime.now(timezone.utc)
    async with TestSession() as session:
        await session.begin()
        try:
            anomaly_id = await _insert_anomaly(session, detected_at)
            scene_id = await _insert_scene(session, detected_at)
            close_id = await _insert_spill(session, scene_id, CLOSE_CENTER_LAT, detected_at)
            far_id = await _insert_spill(session, scene_id, FAR_CENTER_LAT, detected_at)

            matches = await correlate_anomaly(session, anomaly_id)
            match_ids = {row["spill_id"] for row in matches}

            assert close_id in match_ids
            assert far_id not in match_ids
        finally:
            await session.rollback()