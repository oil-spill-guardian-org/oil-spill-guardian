# Correlation Engine (Task 1.2) — build & test in isolation

The correlation query is the **heart of the product**: it joins a vessel anomaly
to a satellite oil-spill polygon **in space AND time**. If this SQL is wrong,
the whole "fusion" story (and the demo's confidence score) collapses, so it was
built and tested in isolation here, before other features depend on it.

## What's in this folder / task

| File | Purpose |
|---|---|
| `backend/app/gis/correlation_engine.py` | The core spatial + temporal correlation query, run via the async SQLAlchemy session |
| `backend/tests/test_correlation_sql.py` | Tests (against the live PostGIS container) proving correct matches + rejection of far/unrelated ones |

## The query (reusable by Task 4.1)

Finds `spill_detections` correlated to a given `anomaly_id` when:

- **Spatial:** the spill polygon is within **5 km (5,000 m)** of the anomaly's
  location — `ST_DWithin` with a `::geography` cast (gives **metres**, not degrees).
- **Temporal:** `anomalies.detected_at` falls within the SAR lookback window of
  the **SAR acquisition time** (`sar_scenes.sensed_at`) — *not* `spill_detections.detected_at`, because SAR revisit is sparse.

```sql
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
    ON ST_DWithin(a.geom::geography, s.geometry::geography, :radius_m)   -- 5 km, metres via ::geography
JOIN sar_scenes sc
    ON sc.id = s.sar_scene_id
WHERE a.id = :anomaly_id
  AND a.detected_at
      BETWEEN sc.sensed_at - interval '1 hour' * :lookback_hours          -- SAR acquisition time
          AND sc.sensed_at + interval '1 hour' * :lookback_hours
ORDER BY distance_m ASC
```

### How to call it

```python
from app.db.session import SessionLocal
from app.gis.correlation_engine import correlate_anomaly

async def run():
    async with SessionLocal() as session:
        matches = await correlate_anomaly(session, anomaly_id=1)  # 5 km, lookback from SAR_LOOKBACK_HOURS (default 72)
        for m in matches:
            print(m["spill_id"], round(m["distance_m"], 1))
```

The query is fully bound-parameter driven — `anomaly_id`, `radius_m`, and
`lookback_hours` are passed as bind params (never interpolated into SQL).

### Tunable parameters

- `radius_m` — default `5000` (metres), override per call.
- `lookback_hours` — default from env **`SAR_LOOKBACK_HOURS`** = `72`, override per call.

## Schema mapping (read before editing)

This targets the **real Task 1.1 schema**, verified against the SQLAlchemy models:

| Task document's illustrative name | Real Task 1.1 column |
|---|---|
| `anomalies.ais_pos_id` | `anomalies.geom` (POINT 4326) — the anomaly denormalizes its own position |
| `sar_scenes.acquired_at` | `sar_scenes.sensed_at` |
| `spill_detections.polygon` | `spill_detections.geometry` (POLYGON 4326) |

The temporal window is symmetric around the SAR acquisition time
(`sensed_at ± lookback_hours`), matching the blueprint's
`BETWEEN acquisition - interval AND acquisition + interval`.

## Running the tests

Requires the PostGIS container (`guardian_postgres`) to be up.

```bash
cd backend
python -m pytest tests/test_correlation_sql.py -v
```

The tests seed rows **inside a transaction and roll back**, so the shared dev
database is left clean. They use a dedicated engine with `NullPool` so each test
gets a fresh connection (avoids asyncpg pooled-connection reuse errors).

### Test cases (acceptance criteria)

1. **`test_close_spill_within_5km_matches`** — anomaly + spill ~500 m apart → **must match**.
2. **`test_far_spill_50km_rejected`** — anomaly + spill ~50 km apart → **must NOT match**.
3. **`test_close_selected_and_far_rejected_together`** — one anomaly near two spills → only the close one is returned.

All three pass:

```
3 passed
```

## Notes for the backend lead (Task 4.1 reuse)

- Reuse **`CORRELATION_SQL`** / `correlate_anomaly()` directly.
- Decide the spatial anchor: `anomalies.geom` (current, no schema change) vs.
  adding an `ais_pos_id` FK to anchor on the raw AIS report. Current choice needs
  no migration.
- `distance_m` is returned per match so downstream confidence-scoring can rank matches.
