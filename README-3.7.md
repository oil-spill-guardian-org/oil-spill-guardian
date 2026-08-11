# Task 3.7 — EUMETSAT Coarse Quasi-Live Conditions Layer

This branch adds a **coarse (~2–4 km) quasi-live conditions layer** refreshed
every 15 minutes over the Indian Ocean via the **EUMETSAT Data Store**.

The layer acts as the *always-fresh backdrop* on the operations map so
operators always have a recent conditions picture even when no Sentinel-1 SAR
pass is available.

## What changed

### `gis/eumetsat_client.py`
New, lightweight client (only `httpx` required) that:

* Searches the EUMETSAT Data Store for the newest ocean-conditions item whose
  footprint overlaps a bounding box.
* Returns the best image asset URL plus freshness metadata.
* Supports configurable collection ID and API key via environment variables.
* Is fully injectable / unit-testable offline (no network required for tests).

### `gis/tests/test_eumetsat_client.py`
9 unit tests covering:

* Graceful `None` return when the API key is missing.
* Successful payload parsing (image URL, date, freshness hours).
* Asset fallback (thumbnail → first image-typed asset).
* `None` return when no image asset is present.
* HTTP error and exception handling.
* Collection ID override from environment.

### `backend/app/services/eumetsat_resolver.py`
New freshness resolver:

* Returns the latest EUMETSAT conditions image URL for a bbox.
* Gracefully returns `available: false` when the API key is missing or the
  request errors (never a 500 for the frontend).
* Clients are injected for tests; defaults construct the real client lazily.

### `backend/app/routers/eumetsat.py`
New FastAPI router exposing:

```
GET /api/eumetsat/conditions
```

Query params:
* `bbox` — `west,south,east,north` (defaults to Mumbai demo box)
* `when`  — ISO-8601 timestamp (defaults to now)

Response shape:
```json
{
  "available": true,
  "source": "eumetsat",
  "provider": "EUMETSAT Data Store",
  "date": "2024-01-15",
  "freshness_hours": 1.5,
  "image_url": "https://...",
  "bbox": [40.0, -40.0, 120.0, 30.0]
}
```

### `backend/tests/test_eumetsat_resolver.py`
5 tests covering:

* Successful resolution with injected client.
* `available: false` when client returns `None`.
* `available: false` when client raises.
* Default bbox from config.
* Router 200 response and 400 bad-bbox rejection.

### `scripts/probe_eumetsat.py`
Live acceptance probe that:

* Probes the EUMETSAT client with and without an API key.
* Optionally hits the `/api/eumetsat/conditions` endpoint.

## Quick start

```bash
# 1. Install Python dependencies
pip install -r backend/requirements.txt

# 2. Start PostGIS (needed for backend integration tests)
docker compose up -d postgres

# 3. Run all GIS + backend tests
python -m pytest gis/tests backend/tests -q

# 4. Verify the EUMETSAT live probe (no key needed for graceful-fail path)
python scripts/probe_eumetsat.py

# 5. Start backend + frontend
uvicorn app.main:app --app-dir backend --reload
cd frontend && npm run dev
```

## Configuration

All EUMETSAT settings have sensible defaults (graceful degradation when the
API key is absent).

| Env var | Default | Purpose |
|---|---|---|
| `EUMETSAT_API_KEY` | *(empty)* | API key from the EUMETSAT Data Store |
| `EUMETSAT_COLLECTION_ID` | `EO:EUMETSAT:MET:OCEAN:INDIAN_OCEAN:15MIN:2KM` | Collection to query |

## Design constraints

* **Always-fresh backdrop** — the conditions layer is displayed as an overlay
  on the Leaflet map with a 15-minute auto-refresh interval.
* **Zero heavy GIS deps in the client** — `gis/eumetsat_client.py` only
  imports `httpx`.
* **Injectable HTTP client** — the client accepts an external `httpx.Client`
  so tests run fully offline.
* **Never 500** — resolver and router both degrade to `available: false` on
  any upstream failure.

## Frontend integration

The `MapView` page now includes an **EUMETSAT Conditions** layer toggle.
When enabled, the frontend fetches `/api/eumetsat/conditions` and displays
the returned image as a Leaflet `ImageOverlay` over the Indian Ocean bbox.
The overlay auto-refreshes every 15 minutes.
