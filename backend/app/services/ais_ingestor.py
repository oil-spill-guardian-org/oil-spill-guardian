"""AIS live-feed ingestor - the pipeline that makes the dashboard feel ALIVE.

Connects to the AISStream.io WebSocket (primary), decodes ``PositionReport`` /
``ShipStaticData`` messages and persists them into PostGIS.

Resilience / reliability
------------------------
* The websocket is held by :class:`AisIngestor` and reconnects with exponential
  backoff: 1s, 2s, 4s, ... capped at 30s. A stream session that stayed up long
  enough resets the backoff so healthy reconnects are instant.
* AISStream outages happen. While the stream is down the ingestor polls the
  fallback providers (Kpler -> DataDocked -> mock) so ship positions keep
  flowing into the DB until the socket reconnects.
* Writes are batched: decoded reports are buffered and flushed every 100
  reports or 5 seconds - never one transaction per message.
* an hourly retention job prunes ``ais_positions`` older than 48h so the
  history table can't balloon.

``ingest_message(msg)`` is exposed as a standalone function so the replay
script (Task 7.1) can push recorded AISStream messages through the exact same
decode / upsert code path without a running websocket.
"""
from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import websockets
from geoalchemy2.elements import WKTElement
from sqlalchemy import bindparam, delete, func
from sqlalchemy.dialects.postgresql import insert as pg_insert

from ..config import settings
from ..db.models import AisPosition, Vessel
from ..db.session import SessionLocal
from .ais_datadocked import DataDockedService
from .ais_kpler import KplerAISService
from .ais_mock_realistic import RealisticMockAISService

# --- tuning knobs ----------------------------------------------------------
STREAM_URL = "wss://stream.aisstream.io/v0/stream"
INITIAL_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 30.0
CONNECT_RESET_SECONDS = 60.0  # a session that survived this long resets backoff
FLUSH_BATCH_SIZE = 100  # flush once this many reports accumulate...
FLUSH_INTERVAL_SECONDS = 5.0  # ...or this long passes, whichever comes first
RETENTION_WINDOW_HOURS = 48
RETENTION_INTERVAL_SECONDS = 3600  # hourly
STREAM_SOURCE = "aisstream"


# --- AISStream message decoders ---------------------------------------------
def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _decode_position(msg: dict) -> dict | None:
    """Extract usable position fields from an AISStream PositionReport.

    SOG and COG arrive in 0.1-knot / 0.1-degree units and are divided by 10
    here (the single source of truth for that conversion).
    """
    body = msg.get("Message") or {}
    meta = msg.get("MetaData") or {}

    mmsi = body.get("MMSI") if body.get("MMSI") is not None else meta.get("MMSI")
    lat_f = _as_float(body.get("Latitude"))
    lon_f = _as_float(body.get("Longitude"))
    if not mmsi or lat_f is None or lon_f is None:
        return None
    try:
        mmsi = int(mmsi)
    except (TypeError, ValueError):
        return None

    sog_f = _as_float(body.get("SpeedOverGround"))
    cog_f = _as_float(body.get("CourseOverGround"))

    heading_raw = body.get("TrueHeading")
    heading = None
    if heading_raw is not None:
        heading_f = _as_float(heading_raw)
        if heading_f is not None and 0 <= heading_f < 360:
            heading = heading_f  # AIS 511 = "not available"; drops out here

    turn_raw = body.get("RateOfTurn")
    turn = None
    if turn_raw not in (None, -128):
        turn = _as_float(turn_raw)  # -128 = N/A

    return {
        "mmsi": mmsi,
        "lat": lat_f,
        "lon": lon_f,
        "speed": None if sog_f is None else sog_f / 10.0,
        "course": None if cog_f is None else cog_f / 10.0,
        "heading": heading,
        "turn_rate": turn,
        "recorded_at": _parse_ts(meta.get("Timestamp") or body.get("Timestamp")),
    }


def _decode_static(raw: dict) -> dict | None:
    """Extract ship static fields from a ShipStaticData message.

    ShipName is '@'-padded in the AIS type-5 payload, so the padding is
    stripped before storing.
    """
    body = raw.get("Message") or {}
    meta = raw.get("MetaData") or {}

    mmsi = body.get("MMSI") if body.get("MMSI") is not None else meta.get("MMSI")
    if not mmsi:
        return None
    try:
        mmsi = int(mmsi)
    except (TypeError, ValueError):
        return None

    name_raw = (
        body.get("ShipName")
        or meta.get("ShipName")
        or meta.get("Name")
        or body.get("Shipname")
    )
    name = name_raw.replace("@", "").strip() if name_raw else None

    callsign = (
        body.get("CallSign")
        or meta.get("CallSign")
        or meta.get("Callsign")
        or body.get("CallSignName")
    )
    imo_raw = body.get("IMO") or meta.get("IMO")
    imo = int(imo_raw) if imo_raw not in (None, 0) else None
    ship_type = body.get("ShipType") or meta.get("ShipType")

    return {
        "mmsi": mmsi,
        "name": name,
        "callsign": callsign if isinstance(callsign, str) else None,
        "imo": imo,
        "ship_type": None if ship_type is None else int(ship_type),
    }


def _message_kind(raw: dict) -> str:
    return raw.get("MetaType") or raw.get("MessageType") or ""


def _to_point(lat: float, lon: float) -> WKTElement:
    return WKTElement(f"POINT({lon} {lat})", srid=4326)


def _parse_ts(iso: str | None) -> datetime | None:
    """Parse an AIS timestamp (naive or Z-suffixed) into an aware UTC datetime.

    The replay pipeline stores ship-reported times so anomalies (esp. the
    30-min gone_dark gap) are scored in *ship-time*, not ingestion wall-time.
    """
    if not iso:
        return None
    try:
        s = iso.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except (TypeError, ValueError):
        return None


# --- vessel upsert statements (one round-trip for the whole batch) ----------
_pos_base = (
    pg_insert(Vessel)
    .values(
        mmsi=bindparam("mmsi"),
        name=bindparam("name"),
        callsign=bindparam("callsign"),
        imo=bindparam("imo"),
        ship_type=bindparam("ship_type"),
        last_speed=bindparam("last_speed"),
        last_heading=bindparam("last_heading"),
        last_course=bindparam("last_course"),
        last_geom=bindparam("last_geom"),
        last_seen_at=bindparam("last_seen_at"),
    )
)
POSITION_VESSEL_UPSERT = _pos_base.on_conflict_do_update(
    index_elements=[Vessel.mmsi],
    set_={
        "last_speed": _pos_base.excluded.last_speed,
        "last_heading": _pos_base.excluded.last_heading,
        "last_course": _pos_base.excluded.last_course,
        "last_geom": _pos_base.excluded.last_geom,
        "last_seen_at": _pos_base.excluded.last_seen_at,
        "updated_at": func.now(),
    },
)

_stat_base = pg_insert(Vessel).values(
    mmsi=bindparam("mmsi"),
    name=bindparam("name"),
    callsign=bindparam("callsign"),
    imo=bindparam("imo"),
    ship_type=bindparam("ship_type"),
)
STATIC_VESSEL_UPSERT = _stat_base.on_conflict_do_update(
    index_elements=[Vessel.mmsi],
    set_={
        "name": _stat_base.excluded.name,
        "callsign": _stat_base.excluded.callsign,
        "imo": _stat_base.excluded.imo,
        "ship_type": _stat_base.excluded.ship_type,
        "updated_at": func.now(),
    },
)


def _position_rows(decoded: dict) -> tuple[AisPosition, dict]:
    """Build the position row + the denormalized vessel state for one report."""
    recorded_at = decoded.get("recorded_at") or datetime.now(UTC)
    position = AisPosition(
        mmsi=decoded["mmsi"],
        geom=_to_point(decoded["lat"], decoded["lon"]),
        speed=decoded["speed"],
        course=decoded["course"],
        heading=decoded["heading"],
        turn_rate=decoded["turn_rate"],
        source=STREAM_SOURCE,
        recorded_at=recorded_at,
    )
    vessel = {
        "mmsi": decoded["mmsi"],
        "name": None,
        "callsign": None,
        "imo": None,
        "ship_type": None,
        "last_speed": decoded["speed"],
        "last_heading": decoded["heading"],
        "last_course": decoded["course"],
        "last_geom": position.geom,
        "last_seen_at": recorded_at,
    }
    return position, vessel


def _static_params(decoded: dict) -> dict:
    return {
        "mmsi": decoded["mmsi"],
        "name": decoded["name"],
        "callsign": decoded["callsign"],
        "imo": decoded["imo"],
        "ship_type": decoded["ship_type"],
    }


# --- standalone entry point (Task 7.1 replay script) ------------------------
async def ingest_message(raw: dict) -> int:
    """Persist one AISStream message immediately in its own transaction.

    Standalone - does not require the websocket or a running ingestor, so the
    Task 7.1 replay script can push recorded messages through the exact same
    decode / upsert path. Returns the number of records written (0 when the
    message type is not handled).
    """
    kind = _message_kind(raw)
    if kind != "PositionReport" and kind != "ShipStaticData":
        return 0

    written = 0
    async with SessionLocal() as session:
        if kind == "PositionReport":
            decoded = _decode_position(raw)
            if decoded is None:
                return 0
            position, vessel = _position_rows(decoded)
            session.add(position)
            await session.execute(POSITION_VESSEL_UPSERT, [vessel])
            written += 1
        else:
            decoded = _decode_static(raw)
            if decoded is None:
                return 0
            await session.execute(STATIC_VESSEL_UPSERT, [_static_params(decoded)])
            written += 1
        await session.commit()
    return written


# --- retention --------------------------------------------------------------
async def retention_loop() -> None:
    """Hourly job: keep the positions table from ballooning."""
    while True:
        try:
            await _prune_old_positions()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - DB hiccup, retry next hour
            print(f"[ais] retention failed: {exc}")
        await asyncio.sleep(RETENTION_INTERVAL_SECONDS)


async def _prune_old_positions() -> None:
    cutoff = datetime.now(UTC) - timedelta(hours=RETENTION_WINDOW_HOURS)
    async with SessionLocal() as session:
        result = await session.execute(
            delete(AisPosition).where(AisPosition.recorded_at < cutoff)
        )
        await session.commit()
    print(
        f"[ais] retention: deleted {result.rowcount} rows older than "
        f"{RETENTION_WINDOW_HOURS}h"
    )


# --- the live feed bot --------------------------------------------------------
class AisIngestor:
    """Owns the AISStream websocket, the batch buffer, and the poll fallback."""

    def __init__(self) -> None:
        south, west, north, east = self._parse_bbox()
        self._bbox = [[south, west], [north, east]]
        self._pending_positions: list[AisPosition] = []
        self._pending_vessels: list[dict] = []
        self._pending_static: list[dict] = []
        self._last_flush = time.monotonic()
        self._poll_calls = self._build_poll_fallbacks(south, west, north, east)

    @staticmethod
    def _parse_bbox() -> tuple[float, float, float, float]:
        parts = settings.ais_bbox.split(",")
        if len(parts) != 4:
            print(f"[ais] WARNING: AIS_BBOX malformed ({settings.ais_bbox!r}) using default")
            return 17.0, 68.0, 23.0, 76.0
        try:
            south, west, north, east = (float(p) for p in parts)
            return south, west, north, east
        except ValueError:
            return 17.0, 68.0, 23.0, 76.0

    @staticmethod
    def _build_poll_fallbacks(
        south: float, west: float, north: float, east: float
    ) -> list[tuple[str, Callable[[], list[dict] | None]]]:
        """Kpler -> DataDocked -> mock; mock only when real sources are absent."""
        calls: list[tuple[str, Callable[[], list[dict] | None]]] = []
        if not settings.ais_use_mock:
            calls.append(
                (
                    "kpler",
                    lambda: KplerAISService().get_positions(
                        south, north, west, east, limit=200
                    ),
                )
            )
            calls.append(
                (
                    "datadocked",
                    lambda: DataDockedService().get_positions(
                        (south + north) / 2.0, (west + east) / 2.0, 50, 300
                    ),
                )
            )
        calls.append(
            (
                "mock",
                lambda: RealisticMockAISService().get_positions(south, north, west, east),
            )
        )
        return calls

    # --- main loop -----------------------------------------------------------
    async def run(self) -> None:
        """Reconnect + keep the DB warm until cancelled. Never exits on its own."""
        backoff = INITIAL_BACKOFF_SECONDS
        while True:
            uptime = 0.0  # session duration (resets every attempt)
            try:
                try:
                    uptime = await self._connect_stream()
                finally:
                    await self._maybe_flush()

                # AISStream is down (or never connected) - keep the feed alive.
                try:
                    await self._poll_once()
                finally:
                    await self._maybe_flush()
            except asyncio.CancelledError:
                await self._flush()
                raise
            except Exception as exc:  # noqa: BLE001 - never let the bot die silently
                print(f"[ais] loop error: {exc}")

            if uptime >= CONNECT_RESET_SECONDS:
                backoff = INITIAL_BACKOFF_SECONDS

            print(f"[ais] reconnect in {backoff:.1f}s (last stream up {uptime:.0f}s)")
            try:
                await asyncio.sleep(backoff)
            except asyncio.CancelledError:
                await self._flush()
                raise
            backoff = min(backoff * 2.0, MAX_BACKOFF_SECONDS)

    async def _connect_stream(self) -> float:
        """Connect -> subscribe -> receive. Returns the session duration (s)."""
        if not settings.aisstream_key:
            print("[ais] no AISSTREAM_KEY set; staying on poll fallback")
            return 0.0

        subscribe = {
            "APIKey": settings.aisstream_key,
            "BoundingBoxes": [self._bbox],
            "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
        }
        started = time.monotonic()
        try:
            async with websockets.connect(
                STREAM_URL, ping_interval=20, ping_timeout=20
            ) as websocket:
                await asyncio.wait_for(websocket.send(json.dumps(subscribe)), 10)
                print(
                    f"[ais] subscribed to AISStream ({self._bbox[0][0]},{self._bbox[0][1]} "
                    f"to {self._bbox[1][0]},{self._bbox[1][1]})"
                )
                async for raw in websocket:
                    await self._on_raw_message(raw)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - AISStream outages are expected
            print(f"[ais] stream error/closed: {exc}")
        return time.monotonic() - started

async def _on_raw_message(self, raw: str | bytes) -> None:
    try:
        msg = json.loads(raw)
    except (ValueError, TypeError):
        return
    try:
        kind = _message_kind(msg)
        if kind == "PositionReport":
            decoded = _decode_position(msg)
            if decoded is not None:
                position, vessel = _position_rows(decoded)
                self._pending_positions.append(position)
                self._pending_vessels.append(vessel)
        elif kind == "ShipStaticData":
            decoded = _decode_static(msg)
            if decoded is not None:
                self._pending_static.append(_static_params(decoded))
        else:
            return
    except Exception as exc:  # noqa: BLE001 - one bad report must not kill the feed
        print(f"[ais] skipped malformed {_message_kind(msg)} message: {exc}")
        return
    if self._should_flush():
        await self._flush()

    # --- batch buffer ---------------------------------------------------------
    def _should_flush(self) -> bool:
        if not (self._pending_positions or self._pending_vessels or self._pending_static):
            return False
        if len(self._pending_positions) >= FLUSH_BATCH_SIZE:
            return True
        return time.monotonic() - self._last_flush >= FLUSH_INTERVAL_SECONDS

    async def _maybe_flush(self) -> None:
        if self._should_flush():
            await self._flush()

    async def _flush(self) -> None:
        if not (self._pending_positions or self._pending_vessels or self._pending_static):
            self._last_flush = time.monotonic()
            return
        async with SessionLocal() as session:
            try:
                if self._pending_positions:
                    session.add_all(self._pending_positions)
                if self._pending_vessels:
                    await session.execute(POSITION_VESSEL_UPSERT, self._pending_vessels)
                if self._pending_static:
                    await session.execute(STATIC_VESSEL_UPSERT, self._pending_static)
                await session.commit()
                print(
                    f"[ais] flushed {len(self._pending_positions)} reports, "
                    f"{len(self._pending_vessels)} vessel states, "
                    f"{len(self._pending_static)} static"
                )
            except Exception as exc:  # noqa: BLE001 - DB hiccup, retry next batch
                print(f"[ais] flush failed: {exc}")
                try:
                    await session.rollback()
                except Exception as rb_exc:  # noqa: BLE001 - connection may be gone too
                    print(f"[ais] rollback failed: {rb_exc}")
            finally:
                self._pending_positions.clear()
                self._pending_vessels.clear()
                self._pending_static.clear()
                self._last_flush = time.monotonic()

    # --- poll fallback ---------------------------------------------------------
    async def _poll_once(self) -> None:
        if not self._poll_calls:
            return
        for source, call in self._poll_calls:
            try:
                rows = await asyncio.to_thread(call)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - provider may fail, keep trying
                print(f"[ais] poll {source} failed: {exc}")
                rows = None
            if rows:
                for row in rows:
                    self._stage_polled(source, row)
                print(f"[ais] poll fallback {source}: {len(rows)} positions")
                break

    def _stage_polled(self, source: str, row: dict) -> None:
        mmsi = row.get("MMSI")
        lat = _as_float(row.get("LATITUDE"))
        lon = _as_float(row.get("LONGITUDE"))
        if not mmsi or lat is None or lon is None:
            return
        try:
            mmsi = int(mmsi)
        except (TypeError, ValueError):
            return
        self._pending_positions.append(
            AisPosition(
                mmsi=int(mmsi),
                geom=_to_point(float(lat), float(lon)),
                speed=_as_float(row.get("SOG")),
                course=_as_float(row.get("COG")),
                heading=_as_float(row.get("HEADING")),
                turn_rate=None,
                source=source,
            )
        )
        name = (row.get("NAME") or "").replace("@", "").strip()
        self._pending_vessels.append(
            {
                "mmsi": int(mmsi),
                "name": name or None,
                "callsign": None,
                "imo": None,
                "ship_type": None,
                "last_speed": _as_float(row.get("SOG")),
                "last_heading": _as_float(row.get("HEADING")),
                "last_course": _as_float(row.get("COG")),
                "last_geom": _to_point(float(lat), float(lon)),
                "last_seen_at": datetime.now(UTC),
            }
        )