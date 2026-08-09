# AIS Live Feed Pipeline — Task 2.1

This is the **live feed watcher**: a background service that keeps the ship
positions on the dashboard looking ALIVE. It connects to AISStream.io, decodes
the AIS units correctly, writes them into PostGIS, and handles disconnects
gracefully so the pipeline never dies silently.

## What it does

- Opens a WebSocket to AISStream.io and subscribes to a bounding box
  (`AIS_BBOX`, default Mumbai demo box `17,68,23,76`).
- Decodes `PositionReport` messages into `ais_positions` rows and `ShipStaticData`
  messages into the `vessels` table.
- Runs **24/7** from server start via the FastAPI lifespan and reconnects with
  exponential backoff on every drop.
- Prunes history **hourly** (`ais_positions` older than `48h`) so the DB can't
  balloon.
- Exposes `ingest_message()` as a standalone entry point for the replay script
  (Task 7.1).

## Files

| File | Purpose |
|---|---|
| `backend/app/services/ais_ingestor.py` | The ingestor class, decoders, batch buffer, retention loop, standalone `ingest_message()` |
| `backend/app/main.py` | Lifespan wiring: starts the ingestor + retention concurrently (`asyncio.gather`), skipped when `REPLAY=1` |
| `backend/app/config.py` | New settings: `aisstream_key`, `replay` |
| `backend/tests/test_ais_ingestor.py` | Decode/units/`@`-padding unit tests |

## How the feed works

### 1. Primary source: AISStream WebSocket

```
wss://stream.aisstream.io/v0/stream
```

Subscribe payload (bbox = South, West, North, East from `AIS_BBOX`):

```json
{
  "APIKey": "<AISSTREAM_KEY>",
  "BoundingBoxes": [[[17.0, 68.0], [23.0, 76.0]]],
  "FilterMessageTypes": ["PositionReport", "ShipStaticData"]
}
```

### 2. Decoding rules (CRITICAL units)

AISStream sends some fields in **0.1 units**. A single decode site enforces the
conversion so nothing downstream gets double-divided:

| AIS field | Stored as | Conversion |
|---|---|---|
| `SpeedOverGround` | `speed` (knots) | `/10.0` (0.1-knot units) |
| `CourseOverGround` | `course` (degrees) | `/10.0` (0.1-degree units) |
| `TrueHeading` 511 (N/A) | `heading = NULL` | filtered in the decoder |
| `ShipName` `@@@@...` padded | `name` | `name.replace('@','').strip()` |

### 3. Write policy — batching

Decoded reports are buffered in memory and flushed in **one transaction**:

- every **100 reports**, or
- every **5 seconds**, whichever comes first.

Never one commit per message. Every flush also upserts the denormalized
vessels row (`last_speed`, `last_heading`, `last_course`, `last_geom`,
`last_seen_at`) so the dashboard reads a vessel's current state from
`vessels` without subquerying history.

### 4. Outage fallback (AISStream is unreliable)

While the socket won't connect/keeps dropping, the ingestor **polls the
existing pull providers** so ships keep flowing into the DB:

```
Kpler → DataDocked → Mock (RealisticMock)
```

- Only the *first* source that returns data in a cycle is used.
- `AIS_USE_MOCK=1` short-circuits straight to mock.
- When a live AISStream feed is back, the loop resumes the socket.

### 5. Retention

Hourly job (3600s interval):

```sql
DELETE FROM ais_positions WHERE recorded_at < now() - interval '48 hours'
```

## Standalone `ingest_message(msg)`

Replay/backfill logic lands here, not in the socket loop:

```python
await ingest_message(payload)   # returns number of rows written
```

It opens its own short session, decodes, upserts, commits, and returns.
It is **not** tied to the websocket or a running ingestor.

## Env vars

| Var | Default | Purpose |
|---|---|---|
| `AISSTREAM_KEY` | *(empty)* | AISStream.io API key. Empty → poll-fallback mode. |
| `AIS_BBOX` | `17,68,23,76` | South,West,North,East of the subscribe box. |
| `AIS_USE_MOCK` | `0` | `1` → use mock provider only. |
| `REPLAY` | `0` | `1` → skip ingestor + retention at boot (replay script owns the feed). |
| `KPLER_API_KEY` / `DATADOCKED_API_KEY` | *(empty)* | Keys for the poll fallback, if provided. |

## Wire-up / lifespan

In `backend/app/main.py` lifetime:

```python
tasks = [asyncio.create_task(ingestor.run()), asyncio.create_task(retention_loop())]
```

Both are started during startup and cancelled via `asyncio.gather(...)` on
shutdown. When `REPLAY=1` neither is created.

## Acceptance checks

After starting the app against a live PostGIS (plus a real or mock key):

- `SELECT count(*) FROM ais_positions` keeps growing after ~10 min.
- Kill/restart the server → it **reconnects automatically** (logged).
- `WHERE recorded_at < now() - interval '1 day'` rows get pruned by the hourly
  job.
- `ingest_message()` is callable standalone from a script/REPL.

## Run tests

```bash
cd backend
python -m pytest tests/test_ais_ingestor.py -v
```

---

# Vessel Anomaly Engine — Task 2.2

The **brains** of anomaly detection: four explainable rules that flag
suspicious ship behaviour, backed by unit-tested pure detectors.

## The four rules

| Rule | Fires when | Severity |
|---|---|---|
| `sudden_stop` | a moving vessel drops below `stop_speed_kn` (1.0 kn) in open water | high |
| `speed_drop` | > `speed_drop_fraction` (50%) deceleration within 5 min from > 5 kn | medium |
| `heading_change` | > 45° turn in 2 min while steaming faster than 8 kn | low |
| `gone_dark` | AIS gap > 30 min, then reappears > 10 km from the dead-reckoned projection | high |

Rules are pure functions (`check_sudden_stop`, `check_speed_drop`,
`check_heading_change`, `check_gone_dark` in `anomaly_detector.py`) fed with
synthetic position series by `tests/test_anomaly_rules.py`.

## Thresholds (tunable, three bands)

Default -> `ANOMALY_RULES` dict, overridable by `ANOMALY_<KEY>` env vars and
re-tunable at runtime through the `app_settings` store (Task 5.1 settings page).

## run_pass() — no reprocessing, no duplicates

`AnomalyDetector.run_pass()` analyses the last 30 minutes of `ais_positions`
and only looks at positions newer than each vessel's persisted **watermark**
(last processed `ais_positions.id`, stored in `app_settings`). Sustained events
(a ship that stays stopped) fire once thanks to per-vessel rule state, and a
DB-side cooldown suppresses repeats of the same open anomaly.

- `GET /api/anomalies/run` — manual pass (debug/demo), idempotent
- `GET /api/anomalies` — recent anomalies
- Background pass every 60 s via `anomaly_loop()` (wired in `app/main.py`)

Anomalies are stored with `type`, `severity` (low/medium/high), the triggering
`ais_pos_id`, spatial `geom`, and `processed=false`.

## Files

| File | Purpose |
| --- | --- |
| `app/services/anomaly_detector.py` | Rules, thresholds, `run_pass()`, background loop |
| `app/repositories/anomaly_repo.py` | Position windows, watermarks, rule state, anomaly writes |
| `app/schemas/anomaly.py` | Threshold/run-report schemas |
| `app/routers/anomalies.py` | `/api/anomalies/run` + listing |
| `tests/test_anomaly_rules.py` | 15 synthetic-series tests (trigger + false-positive guards) |

```bash
cd backend
python -m pytest tests/test_anomaly_rules.py -v
```