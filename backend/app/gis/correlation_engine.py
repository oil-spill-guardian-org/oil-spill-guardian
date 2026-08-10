"""Core correlation engine: spatial + temporal join of anomalies to SAR spills.

This is the heart of the product — it joins a vessel anomaly to a satellite
oil-spill polygon **in space AND time**. If this SQL is wrong, the whole
"fusion" story collapses, so it is built and tested in isolation.

Semantics (matching blueprint 8.3):
  * **Spatial**: a ``spill_detections`` polygon is correlated to an anomaly when
    it lies within ``radius_m`` metres of the anomaly's location, using
    ``ST_DWithin`` with a ``::geography`` cast (gives metres, not degrees).
  * **Temporal**: ``anomalies.detected_at`` must fall within the SAR lookback
    window of the SAR **acquisition time**. We compare against
    ``sar_scenes.sensed_at`` (the satellite overpass / acquisition time), NOT
    against ``spill_detections.detected_at`` — SAR revisit is sparse.
"""
from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Default spatial radius (metres) used by the ST_DWithin spatial join.
CORRELATION_RADIUS_M = 5000
# Default SAR temporal lookback window (hours), overridable via env.
DEFAULT_SAR_LOOKBACK_HOURS = 72
# Spatial radius (metres) used when resolving the SAR scene that "covers" an
# anomaly: we only consider scenes whose footprint is within 50 km.
SCENE_RADIUS_M = 50000


def sar_lookback_hours() -> int:
    """SAR temporal lookback window in hours (env ``SAR_LOOKBACK_HOURS``)."""
    return int(os.getenv("SAR_LOOKBACK_HOURS", str(DEFAULT_SAR_LOOKBACK_HOURS)))


# Schema note — this query targets the REAL Task 1.1 schema, verified against
# the SQLAlchemy models:
#   * app/db/models/anomaly.py         -> anomalies.geom (POINT 4326)
#   * app/db/models/spill_detection.py -> spill_detections.geometry (POLYGON)
#   * app/db/models/sar_scene.py       -> sar_scenes.sensed_at (acquisition time)
#
# The blueprint's illustrative SQL used names that don't exist in Task 1.1
# (``ais_pos_id``, ``s.acquired_at``, ``s.polygon``), so we map to the real
# columns above:
#   * anomalies has no ``ais_pos_id`` — the anomaly denormalizes its own
#     ``geom`` (POINT 4326), which is the vessel position at detection time, so
#     we correlate against ``a.geom``.
#   * spill_detections stores the polygon in a column named ``geometry``.
#   * sar_scenes acquisition time is ``sensed_at`` (not ``acquired_at``).
#
# The window is symmetric around the SAR acquisition time
# (sensed_at - lookback .. sensed_at + lookback), matching the blueprint's
# ``BETWEEN acquisition - interval AND acquisition + interval``.
CORRELATION_SQL = text(
    """
    SELECT
        s.id                          AS spill_id,
        s.sar_scene_id                AS sar_scene_id,
        s.source                      AS source,
        s.confidence                  AS confidence,
        s.area_m2                     AS area_m2,
        s.detected_at                 AS detected_at,
        s.status                      AS status,
        sc.scene_id                   AS scene_id,
        sc.sensed_at                  AS sar_acquired_at,
        ST_Distance(a.geom::geography, s.geometry::geography) AS distance_m
    FROM anomalies a
    JOIN spill_detections s
        ON ST_DWithin(a.geom::geography, s.geometry::geography, :radius_m)
    JOIN sar_scenes sc
        ON sc.id = s.sar_scene_id
    WHERE a.id = :anomaly_id
      AND a.detected_at
          BETWEEN sc.sensed_at - interval '1 hour' * :lookback_hours
              AND sc.sensed_at + interval '1 hour' * :lookback_hours
    ORDER BY distance_m ASC
    """
)


async def correlate_anomaly(
    session: AsyncSession,
    anomaly_id: int,
    *,
    radius_m: int | None = None,
    lookback_hours: int | None = None,
) -> Sequence[dict[str, Any]]:
    """Find ``spill_detections`` correlated to ``anomaly_id``.

    A spill matches when:
      * its polygon is within ``radius_m`` metres of the anomaly's location, and
      * the anomaly was detected within ``lookback_hours`` of the SAR
        acquisition time (``sar_scenes.sensed_at``).

    The query is fully bound-parameter driven — ``anomaly_id`` is never
    interpolated into the SQL string.

    Returns a list of dicts (one per matching spill), each with the computed
    ``distance_m`` so downstream confidence-scoring can rank matches.
    """
    if radius_m is None:
        radius_m = CORRELATION_RADIUS_M
    if lookback_hours is None:
        lookback_hours = sar_lookback_hours()

    result = await session.execute(
        CORRELATION_SQL,
        {
            "anomaly_id": anomaly_id,
            "radius_m": radius_m,
            "lookback_hours": lookback_hours,
        },
    )
    return [dict(row._mapping) for row in result]


# --- closest SAR scene resolution (Task 4.1 fusion step) -----------------------
#
# Before segmenting (Tasks 3.2/3.3) and correlating, the fusion step must know
# *which* SAR acquisition to analyse. A scene is eligible when:
#   * its footprint is within ``SCENE_RADIUS_M`` (50 km) of the anomaly's
#     location -- ``ST_DWithin`` on the footprint polygon, and
#   * the anomaly was detected within the SAR lookback window of the scene's
#     acquisition time (``sar_scenes.sensed_at``).
# The nearest such scene wins (``ORDER BY distance_m ASC``).
CLOSEST_SCENE_SQL = text(
    """
    SELECT
        sc.id                     AS id,
        sc.scene_id               AS scene_id,
        sc.platform               AS platform,
        sc.sensor                 AS sensor,
        sc.sensed_at              AS sensed_at,
        ST_Distance(a.geom::geography, sc.footprint::geography) AS distance_m
    FROM anomalies a
    JOIN sar_scenes sc
        ON ST_DWithin(a.geom::geography, sc.footprint::geography, :scene_radius_m)
    WHERE a.id = :anomaly_id
      AND a.detected_at
          BETWEEN sc.sensed_at - interval '1 hour' * :lookback_hours
              AND sc.sensed_at + interval '1 hour' * :lookback_hours
    ORDER BY distance_m ASC
    LIMIT 1
    """
)


async def find_closest_sar_scene(
    session: AsyncSession,
    anomaly_id: int,
    *,
    lookback_hours: int | None = None,
    scene_radius_m: int | None = None,
) -> dict[str, Any] | None:
    """Resolve the closest eligible SAR scene for ``anomaly_id``.

    Returns a dict describing the scene (``id``, ``scene_id``, ``platform``,
    ``sensor``, ``sensed_at``, ``distance_m``) or ``None`` when no scene covers
    the anomaly within ``scene_radius_m`` metres and the SAR lookback window.
    """
    if lookback_hours is None:
        lookback_hours = sar_lookback_hours()
    if scene_radius_m is None:
        scene_radius_m = SCENE_RADIUS_M

    result = await session.execute(
        CLOSEST_SCENE_SQL,
        {
            "anomaly_id": anomaly_id,
            "lookback_hours": lookback_hours,
            "scene_radius_m": scene_radius_m,
        },
    )
    row = result.first()
    return dict(row._mapping) if row is not None else None
