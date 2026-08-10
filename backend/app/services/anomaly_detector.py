"""Explainable vessel anomaly rules (Task 2.2) - the brains of anomaly detection.

Four rules flag suspicious ship behavior:

* **sudden_stop** - a moving vessel drops below ``stop_speed_kn`` (1.0 kn) in
  open water after steaming at a healthy speed.
* **speed_drop** - more than ``speed_drop_fraction`` (50%) deceleration within
  ``speed_drop_window_min`` (5 min), from a prior speed above
  ``speed_drop_min_speed_kn`` (5 kn).
* **heading_change** - a sharp turn over ``heading_change_deg`` (45 deg) in
  under ``heading_change_window_min`` (2 min) while steaming above
  ``heading_change_min_speed_kn`` (8 kn).
* **gone_dark** - AIS silence longer than ``gone_dark_gap_min`` (30 min), then
  the vessel reappears more than ``gone_dark_offset_km`` (10 km) from the
  dead-reckoned projection of its last known vector.

Thresholds default in ``ANOMALY_RULES``, can be overridden with ``ANOMALY_<KEY>``
env vars, and are re-tunable at runtime via ``app_settings`` (Task 5.1 page).

The four ``check_*`` functions are pure and unit-tested with synthetic series;
``AnomalyDetector.run_pass()`` wires them to the database and only analyses
positions that arrived since the previous pass.
"""
from __future__ import annotations

import asyncio
import os
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from math import asin, atan2, cos, degrees, radians, sin, sqrt
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

# --- rule identity -------------------------------------------------------------
ANOMALY_TYPES = ("sudden_stop", "speed_drop", "heading_change", "gone_dark")

ANOMALY_RULES: dict[str, float] = {
    # sudden_stop
    "stop_speed_kn": 1.0,
    "sudden_stop_min_prior_speed_kn": 3.0,  # was really moving before halting
    # speed_drop
    "speed_drop_fraction": 0.5,  # > 50% loss
    "speed_drop_window_min": 5.0,  # drop must happen within 5 minutes
    "speed_drop_min_speed_kn": 5.0,  # the "before" speed must be meaningful
    # heading_change
    "heading_change_deg": 45.0,
    "heading_change_window_min": 2.0,
    "heading_change_min_speed_kn": 8.0,
    # gone_dark
    "gone_dark_gap_min": 30.0,
    "gone_dark_offset_km": 10.0,
    # de-duplication
    "dedup_cooldown_min": 60.0,  # do not repeat the same open anomaly too soon
}

# Severity stored per rule outcome (low/medium/high).
SEVERITY_BY_RULE: dict[str, str] = {
    "sudden_stop": "high",
    "speed_drop": "medium",
    "heading_change": "low",
    "gone_dark": "high",
}

# Active vessels = vessels with a position inside this window.
ANOMALY_WINDOW_MINUTES = 30
ANOMALY_LOOP_INTERVAL_SECONDS = 60  # run_pass() cadence (30-60s)

_ENV_PREFIX = "ANOMALY_"


@dataclass(frozen=True)
class PositionPoint:
    """A single AIS report distilled to the fields the rules need (pure data)."""

    ais_pos_id: int
    mmsi: int
    lat: float
    lon: float
    speed: float | None  # SOG knots
    course: float | None  # COG degrees (bounds 360)
    heading: float | None  # true heading degrees
    recorded_at: datetime


@dataclass(frozen=True)
class AnomalyHit:
    """A rule outcome ready to be persisted / serialized."""

    type: str
    vessel_id: int
    ais_pos_id: int
    severity: str
    description: str
    lat: float
    lon: float
    detected_at: datetime


# --- geometry helpers -----------------------------------------------------------
def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres."""
    r = 6371.0088
    p1, q1, p2, q2 = (radians(v) for v in (lat1, lon1, lat2, lon2))
    dlat = p2 - p1
    dlon = q2 - q1
    a = sin(dlat / 2.0) ** 2 + cos(p1) * cos(p2) * sin(dlon / 2.0) ** 2
    return 2.0 * r * atan2(sqrt(a), sqrt(1.0 - a))


def _dead_reckon(
    lat: float, lon: float, course_deg: float, speed_kn: float, dt_hours: float
) -> tuple[float, float]:
    """Project (lat, lon) forward along *course_deg* at *speed_kn* for *dt*."""
    dist_km = speed_kn * dt_hours * 1.852
    r = 6371.0088
    delta = dist_km / r
    theta = radians(course_deg)
    p1 = radians(lat)
    q1 = radians(lon)
    p2 = asin(sin(p1) * cos(delta) + cos(p1) * sin(delta) * cos(theta))
    q2 = q1 + atan2(
        sin(theta) * sin(delta) * cos(p1), cos(delta) - sin(p1) * sin(p2)
    )
    return degrees(p2), degrees(q2)


def _delta_deg(a: float | None, b: float | None) -> float | None:
    if a is None or b is None:
        return None
    return min(abs(a - b) % 360.0, 360.0 - abs(a - b) % 360.0)


def _track_angle(point: PositionPoint) -> float | None:
    """True heading when available, else course-over-ground, else None."""
    return point.heading if point.heading is not None else point.course


def _make_hit(
    type_: str, point: PositionPoint, description: str
) -> AnomalyHit:
    return AnomalyHit(
        type=type_,
        vessel_id=point.mmsi,
        ais_pos_id=point.ais_pos_id,
        severity=SEVERITY_BY_RULE[type_],
        lat=point.lat,
        lon=point.lon,
        detected_at=point.recorded_at,
        description=description,
    )


# --- the four explainable rules -------------------------------------------------
def check_sudden_stop(
    series: Sequence[PositionPoint], cfg: dict[str, Any]
) -> list[AnomalyHit]:
    """A moving vessel halts: current speed < ``stop_speed_kn`` in open water.

    Fires once per stop because ``AnomalyDetector`` gates it with per-vessel
    state (a stopped vessel stays stopped, it only recovers when it sails again).
    """
    stop_kn = float(cfg.get("stop_speed_kn", ANOMALY_RULES["stop_speed_kn"]))
    prior_kn = float(
        cfg.get(
            "sudden_stop_min_prior_speed_kn",
            ANOMALY_RULES["sudden_stop_min_prior_speed_kn"],
        )
    )
    hits: list[AnomalyHit] = []
    for prev, cur in pairwise(series):
        if prev.speed is None or cur.speed is None:
            continue
        if prev.speed >= prior_kn and cur.speed < stop_kn:
            hits.append(
                _make_hit(
                    "sudden_stop",
                    cur,
                    f"speed fell from {prev.speed:.1f} to {cur.speed:.1f} kn "
                    f"in open water (threshold {stop_kn:.1f} kn)",
                )
            )
    return hits


def check_speed_drop(
    series: Sequence[PositionPoint], cfg: dict[str, Any]
) -> list[AnomalyHit]:
    """More than ``speed_drop_fraction`` deceleration within the 5-minute window.

    Compares each point against the highest speed seen earlier *inside the
    window*, so a gradual washout of a ``12 -> 6`` kn loss is still caught, and
    skips ahead over the trough so one drop produces one hit.
    """
    window_sec = (
        float(cfg.get("speed_drop_window_min", ANOMALY_RULES["speed_drop_window_min"]))
        * 60.0
    )
    frac = float(cfg.get("speed_drop_fraction", ANOMALY_RULES["speed_drop_fraction"]))
    min_prior = float(
        cfg.get(
            "speed_drop_min_speed_kn", ANOMALY_RULES["speed_drop_min_speed_kn"]
        )
    )
    hits: list[AnomalyHit] = []
    i = 0
    while i < len(series):
        cur = series[i]
        window_speeds: list[float] = []
        j = i - 1
        while (
            j >= 0
            and (cur.recorded_at - series[j].recorded_at).total_seconds() <= window_sec
        ):
            cand_speed: float | None = series[j].speed
            if cand_speed is not None:
                window_speeds.append(cand_speed)
            j -= 1
        best = max(window_speeds) if window_speeds else None
        if (
            best is not None
            and best >= min_prior
            and cur.speed is not None
            and cur.speed <= best * (1.0 - frac)
        ):
            drop_ref: float = best
            hits.append(
                _make_hit(
                    "speed_drop",
                    cur,
                    f"speed fell from {drop_ref:.1f} to {cur.speed:.1f} kn "
                    f"(>{frac * 100:.0f}% loss) within {window_sec / 60.0:.0f} min",
                )
            )
            # skip any further trough points belonging to the same drop
            k = i + 1
            while k < len(series):
                trough_speed = series[k].speed
                if trough_speed is None or trough_speed > drop_ref * (1.0 - frac):
                    break
                k += 1
            i = k
            continue
        i += 1
    return hits


def check_heading_change(
    series: Sequence[PositionPoint], cfg: dict[str, Any]
) -> list[AnomalyHit]:
    """Sharp turn > ``heading_change_deg`` within 2 min while steaming loud."""
    window_sec = (
        float(
            cfg.get(
                "heading_change_window_min", ANOMALY_RULES["heading_change_window_min"]
            )
        )
        * 60.0
    )
    threshold = float(cfg.get("heading_change_deg", ANOMALY_RULES["heading_change_deg"]))
    min_speed = float(
        cfg.get(
            "heading_change_min_speed_kn", ANOMALY_RULES["heading_change_min_speed_kn"]
        )
    )
    hits: list[AnomalyHit] = []
    for prev, cur in pairwise(series):
        if cur.speed is None or cur.speed < min_speed:
            continue
        if (cur.recorded_at - prev.recorded_at).total_seconds() > window_sec:
            continue
        delta = _delta_deg(_track_angle(prev), _track_angle(cur))
        if delta is not None and delta > threshold:
            hits.append(
                _make_hit(
                    "heading_change",
                    cur,
                    f"heading swung {delta:.0f} degrees in under "
                    f"{window_sec / 60.0:.0f} min at {cur.speed:.1f} kn",
                )
            )
    return hits


def check_gone_dark(
    series: Sequence[PositionPoint], cfg: dict[str, Any]
) -> list[AnomalyHit]:
    """AIS gap over ``goneDarkGapMin``, reappearing ``> offsetKm`` off the
    dead-reckoned projection of the last known vector."""
    gap_sec = (
        float(cfg.get("gone_dark_gap_min", ANOMALY_RULES["gone_dark_gap_min"])) * 60.0
    )
    max_off_km = float(cfg.get("gone_dark_offset_km", ANOMALY_RULES["gone_dark_offset_km"]))
    hits: list[AnomalyHit] = []
    for prev, cur in pairwise(series):
        gap = (cur.recorded_at - prev.recorded_at).total_seconds()
        if gap < gap_sec:
            continue
        if prev.course is None:
            continue  # no last vector to dead-reckon from
        proj_lat, proj_lon = _dead_reckon(
            prev.lat,
            prev.lon,
            prev.course,
            prev.speed or 0.0,
            gap / 3600.0,
        )
        off_km = _haversine_km(proj_lat, proj_lon, cur.lat, cur.lon)
        if off_km > max_off_km:
            hits.append(
                _make_hit(
                    "gone_dark",
                    cur,
                    f"no AIS for {gap / 60.0:.0f} min; reappeared "
                    f"{off_km:.1f} km off the dead-reckoned position "
                    f"(threshold {max_off_km:.0f} km)",
                )
            )
    return hits


def evaluate_vessel(
    series: Sequence[PositionPoint],
    cfg: dict[str, Any],
    prior_state: dict[str, bool] | None = None,
) -> tuple[list[AnomalyHit], dict[str, bool]]:
    """Run all four rules over one vessel's series.

    Sustained-state rules (``sudden_stop``, ``speed_drop``) only emit when the
    vessel *enters* the anomalous state - a ship that is already flagged and
    still stopped/reduced does not re-fire. The returned state dict is merged
    back into the persisted state by the caller.
    """
    state = dict(prior_state or {})

    def _gate(rule: str, hits: list[AnomalyHit]) -> list[AnomalyHit]:
        out: list[AnomalyHit] = []
        for hit in hits:
            if not state.get(rule):
                state[rule] = True
                out.append(hit)
        return out

    result: list[AnomalyHit] = []
    result += _gate("sudden_stop", check_sudden_stop(series, cfg))
    result += _gate("speed_drop", check_speed_drop(series, cfg))
    result += check_heading_change(series, cfg)
    result += check_gone_dark(series, cfg)

    # Resolution: once the vessel's latest state is "normal" again the flag is
    # cleared, so its *next* stop/drop is treated as a brand-new event.
    last = series[-1]
    if last.speed is not None:
        if last.speed >= float(cfg.get("stop_speed_kn", ANOMALY_RULES["stop_speed_kn"])):
            state["sudden_stop"] = False
        if last.speed >= float(
            cfg.get(
                "speed_drop_min_speed_kn", ANOMALY_RULES["speed_drop_min_speed_kn"]
            )
        ):
            state["speed_drop"] = False
    return result, state


# --- threshold resolution: defaults < env < app_settings < constructor ----------
def _env_overrides() -> dict[str, float]:
    """Tunable thresholds read from ``ANOMALY_<KEY>`` environment variables."""
    out: dict[str, float] = {}
    for key in ANOMALY_RULES:
        raw = os.getenv(f"{_ENV_PREFIX}{key.upper()}")
        if raw is None:
            continue
        try:
            out[key] = float(raw)
        except ValueError:
            print(f"[anomaly] ignoring bad {_ENV_PREFIX}{key.upper()}={raw!r}")
    return out


def _merge_thresholds(
    pref: dict[str, float],
    persisted: dict[str, Any],
    overrides: dict[str, Any],
) -> dict[str, Any]:
    """defaults < env < app_settings row < per-instance overrides."""
    merged: dict[str, Any] = dict(ANOMALY_RULES)
    merged.update(pref)
    merged.update(persisted)
    merged.update(overrides)
    return merged


class AnomalyDetector:
    """Runs the four rules over recent AIS history; persists the hits.

    Repeated ``run_pass()`` calls only analyse positions newer than the last
    successful pass (per-vessel watermark), so history is never re-scanned and
    the same event is never re-flagged.
    """

    def __init__(
        self,
        session: AsyncSession | None = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        self.session = session
        self._overrides = dict(config) if config else {}

    async def run_pass(
        self, session: AsyncSession | None = None
    ) -> dict[str, Any]:
        """Analyze the last 30 minutes of positions and persist new anomalies.

        Returns the run report (per ``AnomalyRunReport`` schema).
        """
        if session is None:
            session = self.session
        if session is None:
            from ..db.session import SessionLocal

            async with SessionLocal() as own:
                return await self._run_pass_in_session(own)
        return await self._run_pass_in_session(session)

    async def _run_pass_in_session(self, session: AsyncSession) -> dict[str, Any]:
        from ..repositories.anomaly_repo import AnomalyRepo  # avoid import cycle

        repo = AnomalyRepo(session)
        await repo.ensure_schema()

        persisted = await repo.load_rules()
        cfg = _merge_thresholds(_env_overrides(), persisted, self._overrides)
        window_since = datetime.now(UTC) - timedelta(minutes=ANOMALY_WINDOW_MINUTES)

        grouped = await repo.fetch_window(window_since)
        marks = await repo.get_watermarks()
        prior_state = await repo.get_rule_state()

        detected: list[dict[str, Any]] = []
        suppressed = 0
        positions_processed = 0
        # Live events to push to every dashboard once this pass commits.
        live_events: list[dict[str, Any]] = []
        for mmsi, series in grouped.items():
            key = str(mmsi)
            watermark = int(marks.get(key, 0) or 0)
            new_ids = [p for p in series if p.ais_pos_id > watermark]
            if not new_ids:
                continue
            positions_processed += len(new_ids)

            hits, state = evaluate_vessel(series, cfg, prior_state.get(key))

            for hit in hits:
                if hit.ais_pos_id <= watermark:
                    continue  # triggering position already analysed before
                if await repo.has_recent_open(
                    mmsi, hit.type, float(cfg.get("dedup_cooldown_min", 60.0))
                ):
                    suppressed += 1
                    continue
                anomaly = await repo.create_anomaly(hit)
                live_events.append(
                    {
                        "id": anomaly.id,
                        "mmsi": hit.vessel_id,
                        "anomaly_type": hit.type,
                        "severity": hit.severity,
                        "description": hit.description,
                        "lat": hit.lat,
                        "lon": hit.lon,
                        "detected_at": hit.detected_at.isoformat(),
                        "status": anomaly.status,
                    }
                )
                detected.append(
                    {
                        "id": anomaly.id,
                        "vessel_id": hit.vessel_id,
                        "ais_pos_id": hit.ais_pos_id,
                        "type": hit.type,
                        "severity": hit.severity,
                        "description": hit.description,
                        "lat": hit.lat,
                        "lon": hit.lon,
                        "detected_at": hit.detected_at,
                        "processed": False,
                        "status": anomaly.status,
                    }
                )

            marks[key] = new_ids[-1].ais_pos_id
            prior_state[key] = state

        await repo.set_watermarks(marks)
        await repo.set_rule_state(prior_state)
        await session.commit()

        # Task 6.1 live push: emit one {event:'anomaly'} per new detection to
        # every connected dashboard so the operator sees it within ~1s. Lazy
        # import keeps the engine decoupled from the WS router at import time.
        if live_events:
            from ..routers.ws import publish_anomaly

            await asyncio.gather(*(publish_anomaly(event) for event in live_events))

        return {
            "vessels_scanned": len(grouped),
            "positions_processed": positions_processed,
            "detected": detected,
            "duplicates_suppressed": suppressed,
        }


async def anomaly_loop() -> None:
    """Standalone background job: run a pass every ``ANOMALY_LOOP_INTERVAL_SECONDS``.

    Started from the FastAPI lifespan so the engine looks live on its own;
    idempotent, so overlapping manual runs via the debug endpoint are safe.
    """
    while True:
        try:
            await AnomalyDetector().run_pass()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - DB hiccup, retry next tick
            print(f"[anomaly] pass failed: {exc}")
        await asyncio.sleep(ANOMALY_LOOP_INTERVAL_SECONDS)