"""The FUSION step (Task 4.1): AIS anomaly + SAR oil detection -> alert.

Every alert that reaches the dashboard flows through this pipeline. For each
anomaly still sitting at ``processed=false`` it:

1. resolves the closest eligible SAR scene (``find_closest_sar_scene`` - within
   ``SAR_LOOKBACK_HOURS`` and 50 km),
2. preprocesses + segments that scene (Tasks 3.2/3.3, injected so it can be
   swapped for the real model) and inserts any produced spill mask,
3. runs the Task 1.2 spatial + time correlation SQL (``correlate_anomaly``) to
   pair the anomaly with the nearest oil-slick polygon,
4. computes the transparent confidence score (``services/confidence.py``) and
   inserts a ``spill_detections`` row when a mask was produced,
5. inserts an ``alerts`` row when the confidence clears the tunable cutoff.

Robustness contract (judged behaviour): missing scenes, a segmentation model
that returns no mask, or an anomaly with no correlated spill are **graceful
skips** - they are logged, the anomaly is still marked ``processed=true`` and
the pipeline never crashes or wedges.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from geoalchemy2.elements import WKTElement
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Alert, Anomaly, SpillDetection
from ..gis.correlation_engine import (
    CORRELATION_RADIUS_M,
    SCENE_RADIUS_M,
    correlate_anomaly,
    find_closest_sar_scene,
    sar_lookback_hours,
)
from .confidence import compute_confidence, load_alert_cutoff

logger = logging.getLogger("app.services.correlation")

FUSION_LOOP_INTERVAL_SECONDS = 60
DEFAULT_BATCH_LIMIT = 100


@dataclass(frozen=True)
class SegmentMask:
    """A single oil-slick polygon produced by the SAR segmentation model."""

    polygon_wkt: str
    confidence: float  # 0..1 - the model's confidence in this mask
    area_m2: float | None = None


@dataclass
class FusionOutcome:
    """Everything the pipeline did (or skipped) for one anomaly."""

    anomaly_id: int
    processed: bool = True
    matched: bool = False
    alert_created: bool = False
    alert_id: int | None = None
    spill_id: int | None = None
    scene_id: int | None = None
    confidence: float | None = None
    cutoff: float | None = None
    distance_m: float | None = None
    reason: str = "correlated"  # correlated | no_scene | no_correlation | error


# A segmentation model hook: given the resolved scene dict, return the detected
# spill masks (or ``None`` when nothing was found / no provider is wired up).
SegmentFn = Callable[[dict[str, Any]], Awaitable[Sequence[SegmentMask] | None] | Sequence[SegmentMask] | None]


def _noop_segment(scene: dict[str, Any]) -> None:
    """Default segmenter: no Tasks 3.2/3.3 model is wired, so no mask exists.

    Returning ``None`` is a *graceful* "no mask" - the pipeline logs it, skips
    the spill insert and continues with the spatial+time correlation against any
    existing ``spill_detections`` rows (the demo seeds those directly).
    """
    logger.info(
        "no SAR segmentation provider configured; no new mask for scene %s",
        scene.get("scene_id"),
    )


async def _alert_for_anomaly(session: AsyncSession, anomaly_id: int) -> Alert | None:
    """Idempotency guard: never raise a second alert for the same anomaly."""
    return await session.scalar(
        select(Alert).where(Alert.anomaly_id == anomaly_id).limit(1)
    )


async def _insert_masks(
    session: AsyncSession, scene: dict[str, Any], masks: Sequence[SegmentMask]
) -> None:
    """Persist the segmentation output as ``spill_detections`` rows."""
    for mask in masks:
        session.add(
            SpillDetection(
                sar_scene_id=scene["id"],
                source="sar",
                geometry=WKTElement(mask.polygon_wkt, srid=4326),
                confidence=mask.confidence,
                area_m2=mask.area_m2,
                detected_at=scene.get("sensed_at"),
                status="pending",
            )
        )
    await session.flush()


async def run_fusion_step(
    session: AsyncSession,
    anomaly: Anomaly,
    *,
    lookback_hours: int | None = None,
    scene_radius_m: int | None = None,
    radius_m: int | None = None,
    segment_fn: SegmentFn | None = None,
    cutoff: float | None = None,
) -> FusionOutcome:
    """Fuse ONE anomaly with its closest SAR spill and optionally raise an alert.

    ``anomaly`` must be an ORM row already bound to ``session``. The function
    never commits - callers own the transaction - and sets ``processed=true``
    on every handled path (graceful skips included). On an unexpected error the
    partial writes are rolled back and the anomaly is still forced
    ``processed=true`` so the pipeline can never wedge on a poison row.
    """
    if lookback_hours is None:
        lookback_hours = sar_lookback_hours()
    if scene_radius_m is None:
        scene_radius_m = SCENE_RADIUS_M
    if radius_m is None:
        radius_m = CORRELATION_RADIUS_M

    logger.info("fusion: processing anomaly %s (%s)", anomaly.id, anomaly.type)
    try:
        # 1. Resolve the closest eligible SAR scene for this anomaly.
        scene = await find_closest_sar_scene(
            session, anomaly.id, lookback_hours=lookback_hours, scene_radius_m=scene_radius_m
        )
        if scene is None:
            logger.info(
                "fusion: anomaly %s has no SAR scene within %sh / %sm -> skip",
                anomaly.id, lookback_hours, scene_radius_m,
            )
            await _mark_processed(session, anomaly)
            return FusionOutcome(anomaly_id=anomaly.id, reason="no_scene")

        # 2. Preprocess + segment the scene (Tasks 3.2/3.3). No mask = graceful.
        segment = segment_fn or _noop_segment
        try:
            masks = segment(scene)
            if isinstance(masks, Awaitable):
                masks = await masks
        except Exception as exc:  # noqa: BLE001 - a model bug must not crash fusion
            logger.warning("fusion: segmentation failed for anomaly %s: %s", anomaly.id, exc)
            masks = None

        if masks:
            await _insert_masks(session, scene, masks)
        else:
            logger.info(
                "fusion: segmentation for anomaly %s produced no mask -> skip insert",
                anomaly.id,
            )

        # 3. Spatial + time correlation (reuses the Task 1.2 SQL - not rewritten).
        matches = list(
            await correlate_anomaly(
                session, anomaly.id, radius_m=radius_m, lookback_hours=lookback_hours
            )
        )
        if not matches:
            logger.info("fusion: no correlated spill for anomaly %s -> skip", anomaly.id)
            await _mark_processed(session, anomaly)
            return FusionOutcome(anomaly_id=anomaly.id, reason="no_correlation")

        # 4. Best (closest) match drives the confidence score.
        best = dict(matches[0])
        confidence = compute_confidence(
            anomaly.severity, best.get("confidence"), best.get("distance_m")
        )
        threshold = cutoff if cutoff is not None else await load_alert_cutoff(session)

        existing = await _alert_for_anomaly(session, anomaly.id)
        alert_created = False
        alert_id = existing.id if existing is not None else None
        if existing is None and confidence >= threshold:
            # 5. Raised an alert: cutoff cleared -> link back to source rows.
            alert = Alert(
                type="spill",
                severity=anomaly.severity,
                title=(
                    f"SAR oil spill correlated with {anomaly.type} anomaly"
                    f" (MMSI {anomaly.vessel_id or 'unknown'})"
                ),
                message=(
                    "AIS anomaly fused with a SAR oil detection "
                    f"{float(best['distance_m']):.0f} m away; "
                    f"confidence {confidence:.2f} (cutoff {threshold:.2f})."
                ),
                status="open",
                mmsi=anomaly.vessel_id,
                anomaly_id=anomaly.id,
                spill_detection_id=best["spill_id"],
                geom=anomaly.geom,
            )
            session.add(alert)
            await session.flush()
            alert_created = True
            alert_id = alert.id
            logger.info(
                "fusion: alert %s raised for anomaly %s (confidence %.2f >= %.2f)",
                alert_id, anomaly.id, confidence, threshold,
            )
        else:
            logger.info(
                "fusion: anomaly %s confidence %.2f < cutoff %.2f (or alert exists) -> no alert",
                anomaly.id, confidence, threshold,
            )

        await _mark_processed(session, anomaly)
        return FusionOutcome(
            anomaly_id=anomaly.id,
            matched=True,
            alert_created=alert_created,
            alert_id=alert_id,
            spill_id=best["spill_id"],
            scene_id=scene["id"],
            confidence=confidence,
            cutoff=threshold,
            distance_m=best["distance_m"],
            reason="correlated",
        )
    except Exception:
        logger.exception("fusion: anomaly %s failed", anomaly.id)
        await session.rollback()
        # Force processed=true by SQL (the ORM object may be stale after rollback)
        # so a poison row never blocks the pass again.
        await session.execute(
            update(Anomaly).where(Anomaly.id == anomaly.id).values(processed=True)
        )
        await session.flush()
        return FusionOutcome(anomaly_id=anomaly.id, reason="error")


async def _mark_processed(session: AsyncSession, anomaly: Anomaly) -> None:
    """Set ``processed=true`` and flush (graceful-skip contract)."""
    anomaly.processed = True
    await session.flush()


async def process_unprocessed_anomalies(
    session: AsyncSession,
    *,
    limit: int = DEFAULT_BATCH_LIMIT,
    segment_fn: SegmentFn | None = None,
    cutoff: float | None = None,
    commit: bool = True,
) -> list[FusionOutcome]:
    """Run the fusion step over every anomaly still at ``processed=false``.

    Each anomaly is handled in its own try block (via :func:`run_fusion_step`),
    so one bad row cannot stop the rest. Returns one outcome per anomaly. The
    batch is committed by default (production loops and the debug endpoint want
    the writes persisted); tests pass ``commit=False`` to keep their own
    transaction and roll back, so the shared database stays clean.
    """
    rows = (
        await session.execute(
            select(Anomaly)
            .where(Anomaly.processed == False)
            .order_by(Anomaly.detected_at.asc())
            .limit(limit)
            # Lock the picked rows so an overlapping run (background loop vs.
            # the debug endpoint) can never process the same anomaly twice and
            # raise a duplicate alert for it.
            .with_for_update(skip_locked=True)
        )
    ).scalars().all()

    outcomes: list[FusionOutcome] = []
    for anomaly in rows:
        outcomes.append(
            await run_fusion_step(session, anomaly, segment_fn=segment_fn, cutoff=cutoff)
        )
    if commit:
        await session.commit()
    return outcomes


async def correlation_loop() -> None:
    """Background job: fuse new unprocessed anomalies every minute.

    Mirrors ``anomaly_loop`` - idempotent (only ``processed=false`` rows are
    picked up, and every handled anomaly is flipped to true), so overlapping
    manual runs via the debug caller are safe.
    """
    from ..db.session import SessionLocal  # defer: avoid a heavy import at module load

    while True:
        try:
            async with SessionLocal() as session:
                outcomes = await process_unprocessed_anomalies(session)
                if outcomes:
                    alerts = sum(1 for o in outcomes if o.alert_created)
                    skipped = sum(1 for o in outcomes if o.reason != "correlated")
                    logger.info(
                        "fusion: pass done - %d anomaly(s), %d alert(s), %d skip(s)",
                        len(outcomes), alerts, skipped,
                    )
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - DB hiccup, retry next tick
            logger.error("fusion: pass failed: %s", exc)
        await asyncio.sleep(FUSION_LOOP_INTERVAL_SECONDS)