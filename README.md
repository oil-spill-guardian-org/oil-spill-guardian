# Oil Spill Guardian

Monorepo for the Oil Spill Guardian application.

## Structure

- `frontend/` — React + TypeScript (Vite) single-page application
- `backend/` — FastAPI service (uvicorn entry point: `app.main:app`)
- `ai/` — AI model artifacts (git-ignored contents under `ai/models/`)
- `gis/` — **Sentinel-1 / Copernicus client + NASA GIBS daily-browse fallback**
  (auth, scene search, local scene cache, true-color tiles)
- `scripts/` — probe & verification scripts (CDSE, AIS, cache)

## Sentinel-1 Copernicus client (auth + search + local cache)

Owns all Copernicus Data Space Ecosystem (CDSE) integration. Everything lives
in `gis/`:

- `gis/sentinel_client.py` — OAuth2 token manager (password-grant first,
  client-credentials fallback, **auto-refresh before expiry**) + `search_scene`
  that returns the nearest SENTINEL‑1 **GRD/GRDH** scene (prefers **IW**) to a
  `(lat, lon, time)` within `SAR_LOOKBACK_HOURS` (default 72 h), with id,
  GeoJSON footprint, acquisition time and title.
- `gis/prefetch_demo.py` — background job that **pre-downloads 3–5 GRD scenes**
  (Mumbai demo box) into `gis/scenes/` so the live demo never waits on a
  1–2 GB download. Each cached scene gets `scene.json` + `preview.png` +
  a full-resolution VV TIFF (when CDSE S3 keys are set). Downloads are
  threaded and integrity-checked (corrupt/same-size files are re-fetched).
- `scripts/probe_sentinel.py` — live acceptance probe (token refresh, STAC
  search for a seeded coordinate, cache listing).
- `scripts/probe_gibs.py` — live acceptance probe for the **NASA GIBS** daily
  true-color browse fallback (newest-tile discovery + tile fetch).
- `scripts/verify_cache.py` — offline verification that every cached TIFF
  opens with `rasterio` and yields finite pixels.

**On-demand read path:** rasterio can stream COG pixels straight from CDSE S3
(`s3://eodata/…`) for uncached scenes; `scene.open_rasterio()` is **local-first**
so cached scenes open off disk with zero network.

**In the app:** the backend exposes the cache as a zero-network catalogue —

```
GET /api/scenes                    # list (footprints, files, pixel summary)
GET /api/scenes/{id}               # cached scene metadata
GET /api/scenes/{id}/footprint     # GeoJSON footprint
GET /api/scenes/{id}/preview.png   # thumbnail
GET /api/scenes/{id}/stats         # rasterio-proven window statistics
```

and the frontend shows a scene browser (thumbnails + footprint map + local
pixel stats). Full module docs: `gis/README.md`.

### Configuration (`.env`, git-ignored)

```
CDSE_CLIENT_ID / CDSE_CLIENT_SECRET   # OAuth2 client (optional +CDSE_USERNAME/PASSWORD)
CDSE_S3_ACCESS_KEY / CDSE_S3_SECRET_KEY  # for full-res TIFF download & S3 reads
SAR_LOOKBACK_HOURS                    # optional, default 72
```

### Running it

```bash
# 1. live acceptance probe (token + nearest GR scene for a seeded point)
python scripts/probe_sentinel.py

# 2. pre-download 3-5 demo scenes into gis/scenes/ (run once)
python -m gis.prefetch_demo --scenes 4

# 3. offline verification of the cached TIFFs
python scripts/verify_cache.py

# 4. backend + frontend so the scene browser works
.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --reload
# in another terminal:
cd frontend && npm run dev        # browse http://localhost:5173

# tests
python -m pytest gis/tests backend/tests
```

### Acceptance (task 3.1)

- ✅ probe for a seeded coordinate returns ≥1 SENTINEL-1 GR scene
- ✅ 3–5 demo scenes cached locally in `gis/scenes/`
- ✅ token auto-refreshes without error
- ✅ lint: `ruff check gis scripts backend/app/routers` · frontend: `npm run build` + `npm run lint`

> `gis/scenes/*` and all downloaded data are git-ignored — a fresh clone must
> re-run step 2 to populate the cache.

### GIBS daily optical browse (freshness fallback, task 3.6)

When CDSE has **no recent Sentinel-1 pass** for the demo area, the app falls
back to NASA EOSDIS **GIBS** daily true-color browse imagery — free, global,
~3 h latency, covering Mumbai daily. `gis/gibs_client.py` (+ `backend/app/routers/imagery.py`)
expose a CDSE-first / GIBS-fallback picture:

```bash
# live probe (no key needed for default layers)
python scripts/probe_gibs.py

# API: best-available imagery for the demo box, then GIBS-only debug
curl http://localhost:8000/api/imagery/current
curl http://localhost:8000/api/imagery/latest
curl http://localhost:8000/api/imagery/hybrid   # SAR + NASA browse + geostationary
```

- Acceptance: `python scripts/probe_gibs.py` fetches a real `image/jpeg` tile
  over Mumbai and prints the newest browse date; `/api/imagery/current` returns
  `source: "cdse"` when a fresh scene exists, `source: "gibs"` otherwise, and
  `available: false` (never 500) when every source fails.
- Config: `GIBS_LAYERS` / `GIBS_ZOOM` / `GIBS_LOOKBACK_DAYS` / `GIBS_TOKEN`
  (token optional). See [gis/README.md](gis/README.md).
### EUMETSAT coarse conditions backdrop (task 3.7)

A new **coarse (~2–4 km) quasi-live conditions layer** refreshed every 15 min
over the Indian Ocean via the EUMETSAT Data Store acts as the *always-fresh
backdrop* on the operations map:

```bash
# 1. API: latest conditions for the demo box
curl http://localhost:8000/api/eumetsat/conditions

# 2. Live probe
python scripts/probe_eumetsat.py
```

- Acceptance: `/api/eumetsat/conditions` returns `available: true` with an
  `image_url` when `EUMETSAT_API_KEY` is set, and `available: false`
  (never 500) when it is missing or the request fails.
- Config: `EUMETSAT_API_KEY` / `EUMETSAT_COLLECTION_ID` in `.env`.
  Free registration at https://eumetsat.int/data-store.


## Getting started

### Frontend

```bash
cd frontend
npm install
npm run dev
```

Serves the Vite app on http://localhost:5173.

### Backend

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate   |   macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

OpenAPI docs at http://localhost:8000/docs.

### Database (PostGIS)

The system's single source of truth is a PostgreSQL + PostGIS database managed
through SQLAlchemy 2.0. It exposes 7 tables (`vessels`, `ais_positions`,
`anomalies`, `sar_scenes`, `spill_detections`, `alerts`, `app_settings`) with
spatial indexes and a tunable key/value settings store.

```bash
docker compose up -d postgres            # start DB (mounts docker/postgres/01-init.sql)
python scripts/create_tables.py          # idempotent: create all tables
```

See **[docs/DATABASE.md](docs/DATABASE.md)** for the full schema, file layout,
and how to run/verify it.

### Tests

```bash
cd backend
pytest
```