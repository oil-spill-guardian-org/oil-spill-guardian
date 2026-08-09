"""Persistence layer for vessel anomaly detection (Task 2.2).

Owns every query the engine needs:

* the recent ``ais_positions`` window grouped per vessel (the raw material of a
  ``run_pass()``),
* per-vessel **watermarks** (last processed ``ais_positions.id``) so nothing is
  re-processed between passes,
* per-vessel rule **state** so a sustained event (a ship that stays stopped)
  does not re-fire, and
* the ``anomalies`` write path (including the triggering ``ais_pos_id``).

Watermarks and rule state are stored in the key/value ``app_settings`` table -
the same mechanism the Task 5.1 Settings page uses.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from geoalchemy2.elements import WKTElement
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AisPosition, Anomaly, AppSetting
from ..services.anomaly_detector import AnomalyHit, PositionPoint

# ``app_settings`` keys owned by the anomaly engine.
WATERMARKS_KEY = "anomaly.watermarks"
STATE_KEY = "anomaly.state"
RULES_KEY = "anomaly_rules"

# Databases created before Task 2.2 have ``anomalies`` without ``ais_pos_id``;
# ``metadata.create_all`` never alters an existing table, so we top it up here.
_ADD_AIS_POS_COLUMN = text(
    "ALTER TABLE anomalies ADD COLUMN IF NOT EXISTS ais_pos_id BIGINT"
)


def _point_wkt(lon: float, lat: float) -> WKTElement:
    return WKTElement(f"POINT({lon} {lat})", srid=4326)


class AnomalyRepo:
    """Anomaly-engine reads/writes against the database."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # --- schema safety --------------------------------------------------------
    async def ensure_schema(self) -> None:
        """Idempotent best-effort ALTER so pre-existing DBs get the column."""
        try:
            await self.session.execute(_ADD_AIS_POS_COLUMN)
            await self.session.flush()
        except Exception:  # noqa: BLE001 - PG unaware / table missing
            await self.session.rollback()

    # --- positions -------------------------------------------------------------
    async def fetch_window(self, since: datetime) -> dict[int, list[PositionPoint]]:
        """All positions newer than ``since``, grouped by MMSI and time-sorted.

        Returns pure :class:`PositionPoint` objects so the rule engine never has
        to touch ORM objects or PostGIS geometry.
        """
        stmt = (
            select(
                AisPosition.id,
                AisPosition.mmsi,
                AisPosition.speed,
                AisPosition.course,
                AisPosition.heading,
                AisPosition.recorded_at,
                func.ST_X(AisPosition.geom).label("lon"),  # type: ignore[attr-defined]
                func.ST_Y(AisPosition.geom).label("lat"),  # type: ignore[attr-defined]
            )
            .where(AisPosition.recorded_at >= since)
            .order_by(AisPosition.recorded_at.asc(), AisPosition.id.asc())
        )
        rows = (await self.session.execute(stmt)).all()

        grouped: dict[int, list[PositionPoint]] = {}
        for row in rows:
            grouped.setdefault(row.mmsi, []).append(
                PositionPoint(
                    ais_pos_id=row.id,
                    mmsi=row.mmsi,
                    lat=float(row.lat),
                    lon=float(row.lon),
                    speed=row.speed,
                    course=row.course,
                    heading=row.heading,
                    recorded_at=row.recorded_at,
                )
            )
        return grouped

    # --- persistent engine state (watermarks + rule state) ----------------------
    async def get_watermarks(self) -> dict[str, int]:
        """``str(mmsi) -> last processed ais_positions.id`` per vessel."""
        raw = await self._load_bucket(WATERMARKS_KEY)
        return {str(k): int(v) for k, v in raw.items() if v is not None}

    async def set_watermarks(self, marks: dict) -> None:
        await self._write_bucket(WATERMARKS_KEY, marks)

    async def get_rule_state(self) -> dict:
        """Persisted per-vessel per-rule active flags (or an empty dict)."""
        return await self._load_bucket(STATE_KEY)

    async def set_rule_state(self, state: dict) -> None:
        await self._write_bucket(STATE_KEY, state)

    async def _load_bucket(self, key: str) -> dict:
        row = await self.session.scalar(select(AppSetting).where(AppSetting.key == key))
        value = row.value if row is not None else None
        return dict(value) if isinstance(value, dict) else {}

    async def _write_bucket(self, key: str, value: dict) -> None:
        await self.session.execute(
            pg_insert(AppSetting)
            .values(key=key, value=value)
            .on_conflict_do_update(
                index_elements=[AppSetting.key],
                set_={"value": value, "updated_at": func.now()},
            )
        )

    # --- anomalies ---------------------------------------------------------------
    async def load_rules(self, extra: dict | None = None) -> dict:
        """Tunable thresholds stored in ``app_settings`` (env/a default merge is
        left to the engine; this only reads the persisted row)."""
        row = await self.session.scalar(select(AppSetting).where(AppSetting.key == RULES_KEY))
        value = row.value if row is not None else None
        if isinstance(value, dict):
            return dict(value) if extra is None else {**extra, **value}
        return {} if extra is None else extra

    async def has_recent_open(self, mmsi: int, type: str, cooldown_min: float) -> bool:
        """True when the vessel already has an open anomaly of ``type`` younger
        than ``cooldown_min`` minutes - suppresses one-event duplicates."""
        cutoff = datetime.now(UTC) - timedelta(minutes=cooldown_min)
        row = await self.session.scalar(
            select(Anomaly.id)
            .where(
                Anomaly.vessel_id == mmsi,
                Anomaly.type == type,
                Anomaly.status == "open",
                Anomaly.detected_at >= cutoff,
            )
            .limit(1)
        )
        return row is not None

    async def create_anomaly(self, hit: AnomalyHit) -> Anomaly:
        """Persist one detected anomaly (type/severity/ais_pos_id/processed=false)."""
        anomaly = Anomaly(
            vessel_id=hit.vessel_id,
            ais_pos_id=hit.ais_pos_id,
            type=hit.type,
            severity=hit.severity,
            description=hit.description,
            geom=_point_wkt(hit.lon, hit.lat),
            detected_at=hit.detected_at,
            processed=False,
            status="open",
        )
        self.session.add(anomaly)
        await self.session.flush()
        return anomaly

    async def list_recent(self, limit: int = 100) -> list[Anomaly]:
        rows = await self.session.execute(
            select(Anomaly).order_by(Anomaly.detected_at.desc()).limit(limit)
        )
        return list(rows.scalars())