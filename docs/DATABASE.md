# Oil Spill Guardian — Database Layer

This is the **single source of truth** for the whole system. Every other task
reads/writes these tables, so they are versioned and reviewed in this branch.

## Stack

- **PostgreSQL 16 + PostGIS** (`postgis/postgis:16-3.4`) — spatial extension for
  all point / polygon geometry.
- **SQLAlchemy 2.0** (async, `asyncpg`) — ORM with `Mapped[...]` typed columns.
- **geoalchemy2** — geometry columns with SRID 4326.

Connection string (see `docker-compose.yml` and `backend/app/config.py`):

```
postgresql+asyncpg://guardian:guardian@localhost:5432/guardian
```

## Tables (7)

| Table | Purpose | Geometry | Spatial index | Query (B-tree) indexes |
|---|---|---|---|---|
| `vessels` | One row per vessel, holds the **denormalized latest state** (`last_speed`, `last_heading`, `last_course`, `last_geom`, `last_seen_at`) so dashboards avoid subqueries over history | `last_geom` POINT | GiST | PK `mmsi` |
| `ais_positions` | Raw decoded AIS position reports | `geom` POINT | GiST | `mmsi`, `recorded_at` |
| `anomalies` | Detected vessel behavior anomalies. `processed BOOLEAN DEFAULT false` so the correlation pipeline runs once per anomaly | `geom` POINT | GiST | `vessel_id`, `detected_at`, `processed` |
| `sar_scenes` | Satellite SAR scenes (e.g. Sentinel-1) used for spill analysis. `scene_id` is unique | `footprint` POLYGON | GiST | `scene_id` (unique) |
| `spill_detections` | Detected oil-slick footprints (SAR or crowd report), linked to a scene | `geometry` POLYGON | GiST | `sar_scene_id`, `detected_at`, `status` |
| `alerts` | User-facing alerts raised from an anomaly or a spill detection (FKs link back to the source rows) | `geom` POINT | GiST | `mmsi`, `status`, `created_at` |
| `app_settings` | Key/value store of **tunable thresholds** used by the Settings UI (Task 5.1) | — | — | PK `key` |

### Notes on design

- `vessels.mmsi` is a **natural key** (from AIS), NOT auto-generated — it is
  declared `autoincrement=False`.
- `app_settings` uses `key TEXT PRIMARY KEY, value JSONB` so thresholds can be
  added without schema changes.
- `anomalies.processed` defaults to `false` so each anomaly is correlated exactly
  once.

## File layout

```
docker/postgres/01-init.sql     # CREATE EXTENSION IF NOT EXISTS postgis
docker-compose.yml              # postgres service + init.sql mount + healthcheck
backend/app/db/base.py          # DeclarativeBase + metadata naming convention
backend/app/db/session.py       # async engine, session factory, get_db, create_all
backend/app/db/models/          # 7 ORM models (one per table)
scripts/create_tables.py        # idempotent metadata.create_all runner
```

## How to run

```bash
# 1. Start Postgres (mounts 01-init.sql on first init of a fresh volume)
docker compose up -d postgres

# 2. Create a venv and install dependencies
cd backend
python -m venv .venv
.venv\Scripts\activate          # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt

# 3. Create the tables (idempotent — safe to run any number of times)
cd ..
python scripts/create_tables.py

# 4. Verify
docker compose exec -T postgres psql -U guardian -d guardian -c '\d ais_positions'
#   -> should show: ix_ais_positions_geom  gist (geom)
```

`create_tables.py` uses `metadata.create_all`, which only creates missing objects,
so running it twice is a no-op (verified).
