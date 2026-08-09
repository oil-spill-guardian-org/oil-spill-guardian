# Task 3.6 — NASA VIIRS/MODIS Optical Browse Provider

This branch adds a **free, keyless NASA GIBS (Global Imagery Browse Services)**
true-color optical browse fallback to Oil Spill Guardian.

When the primary Sentinel-1 SAR source (CDSE) has no fresh scene, the backend
automatically falls back to a NASA GIBS tile set that is at most ~3–5 h old.
This guarantees the frontend always has *some* recent imagery to show the
operator.

## What changed

### `gis/gibs_client.py`
New, lightweight WMTS client (only `httpx` required) that:

* Discovers the newest available true-color tile date for a bounding box.
* Builds real EPSG:4326 `250m` tile URLs using the actual GIBS tile-matrix grid.
* Supports multiple layers in preference order:
  `MODIS_Terra` → `VIIRS_SNPP` → `VIIRS_NOAA20` → `MODIS_Aqua`.
* Is fully injectable / unit-testable offline (no network required for tests).

### `gis/tests/test_gibs_client.py`
14 unit tests covering:

* Tile math (matrix → row/col for real EPSG:4326 grid bounds).
* URL templating (`.jpeg`, `250m/` prefix, correct row/col order).
* Layer probing, newest-date discovery, bbox→tile conversion, and settings.

### `backend/app/services/imagery_resolver.py`
New freshness resolver with the following decision chain:

1. **CDSE Sentinel-1** (primary, analysis-grade SAR)
   Returns a cached/on-demand S1 GRD scene when one exists within
   `imagery_recent_window_hours` (default 48 h).

2. **NASA GIBS** (fallback, daily optical browse)
   Returns a true-color tile set whenever CDSE has no fresh scene.

3. **None** — cleanly reports `available: false` when every source fails
   (never a 500 for the frontend).

### `backend/app/routers/imagery.py`
New FastAPI router exposing:

```
GET /api/imagery/resolve
```

Query params:
* `bbox` — `west,south,east,north` (defaults to Mumbai demo box)
* `when`  — ISO-8601 timestamp (defaults to now)

Response shape:
```json
{
  "available": true,
  "source": "gibs",
  "layer": "MODIS_Terra_CorrectedReflectance_TrueColor",
  "date": "2026-08-09",
  "tiles": [
    "https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/.../250m/8/62/224.jpeg",
    "..."
  ]
}
```

### `backend/tests/test_imagery_resolver.py`
9 tests covering:

* CDSE-first preference.
* GIBS fallback when CDSE is empty/expired/errors.
* No-source reporting (`available: false`).
* Error propagation.

### `scripts/probe_gibs.py`
Live acceptance probe that:

* Probes the GIBS capabilities endpoint.
* Computes center tiles for the Mumbai demo box.
* Discovers the newest available browse date.
* Fetches a representative tile and validates it is a real JPEG.

## Quick start

```bash
# 1. Install Python dependencies (sqlalchemy, asyncpg, rasterio, pytest-asyncio)
pip install sqlalchemy asyncpg rasterio pytest-asyncio

# 2. Start PostGIS (needed for backend integration tests)
docker compose up -d postgres

# 3. Run all tests
python -m pytest gis/tests backend/tests -q

# 4. Verify the GIBS live probe
python scripts/probe_gibs.py
```

## Configuration

All GIBS settings have sensible defaults and require no API keys.

- `GIBS_TOKEN` — optional Earthdata Login token passed via `?token=`. Leave empty
  for the default keyless access.
- `GIBS_LAYERS` — comma-separated list of layer names in preference order.
  Defaults to `MODIS_Terra_CorrectedReflectance_TrueColor,VIIRS_SNPP_CorrectedReflectance_TrueColor,VIIRS_NOAA20_CorrectedReflectance_TrueColor,MODIS_Aqua_CorrectedReflectance_TrueColor`.
- `GIBS_ZOOM` — max tile-matrix level for the `250m` set. Defaults to `8`.

## Design constraints

* **Browse tiles only** — GIBS is used as a *visual context* fallback, never as
  the analysis-grade SAR path (which remains Sentinel-1 on CDSE).
* **Zero heavy GIS deps in the client** — `gis/gibs_client.py` only imports
  `httpx`; `rasterio` is used only in backend tests and the optional
  `open_rasterio()` path.
* **Injectable HTTP + Sentinel client** — both `GibsClient` and the resolver
  accept external clients so tests run fully offline.

## Backend integration

The resolver is wired into the FastAPI app in `backend/app/main.py`:

```python
from .routers import health, imagery, scenes
```

So the `/api/imagery/resolve` endpoint is live as soon as the backend starts.
