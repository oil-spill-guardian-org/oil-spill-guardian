# gis/ — Copernicus / Sentinel-1 + NASA GIBS client

Everything that talks to Copernicus Data Space Ecosystem (CDSE) **and** to NASA
EOSDIS GIBS (the daily optical browse fallback) lives here.

```
gis/
  sentinel_client.py   # CDSE: token helper, STAC search, scene model, cache helpers
  gibs_client.py       # NASA GIBS: daily true-color browse tiles (freshness fallback)
  prefetch_demo.py     # background job: pre-cache GRD scenes for the demo
  scenes/              # local scene cache (git-ignored content, see index.json)
```

## Quick start

```bash
# 1. set credentials in the repo root .env (already done for the team):
#    CDSE_CLIENT_ID / CDSE_CLIENT_SECRET   (OAuth2 client from apps.dataspace.copernicus.eu)
#    CDSE_USERNAME / CDSE_PASSWORD         (optional, password-grant primary path)
#    SAR_LOOKBACK_HOURS                    (optional, default 72)

# 2. search for the nearest S1 GRD scene to a point/time
python scripts/probe_sentinel.py --lat 20 --lon 72 --when 2024-01-15T05:00:00Z

# 3. pre-download demo scenes into gis/scenes/ (run once, "by Day 2-3")
python -m gis.prefetch_demo --scenes 4

# 4. verify the cache (offline checks that every TIFF opens + has finite pixels)
python scripts/verify_cache.py
```

## The one function you need

```python
from gis import SentinelClient

with SentinelClient() as client:
    scene = client.search_scene(lat=20.0, lon=72.0, when="2024-01-15T05:00:00Z")
    print(scene.id, scene.acquisition_time, scene.footprint, scene.title)
```

Returns the **nearest** SENTINEL-1 GRD scene to `(lat, lon)` within
`± SAR_LOOKBACK_HOURS` (default 72 h) of `when`:

- only GRD products (`title`/`product:type` contains `GRD`, not SLC),
- prefers high-res **GRDH** products,
- prefers **IW** swath when available,
- ranked by absolute acquisition-time distance.

Fields returned: `id`, `title`, `acquisition_time`, `footprint` (GeoJSON),
plus `s3_root`, polarization asset map, thumbnail, and time distance.

## Auth (implemented)

1. **password grant** (`CDSE_USERNAME`/`CDSE_PASSWORD`) — primary.
2. fallback **client_credentials** (`CDSE_CLIENT_ID`/`CDSE_CLIENT_SECRET`).
3. `refresh_token` grant reused when the previous flow returned one.

Tokens are cached in-memory and **auto-refresh before expiry**
(`refresh_before_seconds`, default 90 s) — verified by `gis/tests/`.

## The fast on-demand read path (rasterio `s3://`)

STAC items carry the product's S3 root, e.g.

```
s3://eodata/Sentinel-1/SAR/IW_GRDH_1S-COG/2024/01/13/S1A_IW_GRDH_1SDV_....COG.SAFE/
```

Newer GRD products are Cloud-Optimized GeoTIFFs (`title` ends `_COG`), so
rasterio can read the VV/VH amplitude bands **directly from S3**, window by
window, with no full download:

```python
import os
os.environ["CDSE_S3_ACCESS_KEY"] = "..."   # from dashboard -> S3 (eodata-s3keysmanager)
os.environ["CDSE_S3_SECRET_KEY"] = "..."

with client.search_scene(20.0, 72.0, when="2024-01-15T05:00:00Z") as scene:  # noqa
    with scene.open_rasterio() as ds:       # local-cache first, else rasterio s3://
        vv = ds.read(1)                      # streams only requested windows
```

> `open_rasterio` is **local-first**: scenes pre-downloaded into
> `gis/scenes/` open straight from the local measurement TIFF with zero
> network; only *uncached* scenes need the S3 credentials above.

## Local scene cache (`gis/scenes/`)

`prefetch_demo.py` pre-caches **3-5 GRD scenes covering the Mumbai demo box**
into `gis/scenes/` so the live demo never waits on a download:

```
gis/scenes/index.json            # searchable index (id -> title/time/footprint/files)
gis/scenes/<scene_id>/scene.json # full metadata incl. footprint, S3/HTTP URIs, sizes
gis/scenes/<scene_id>/preview.png# official CDSE thumbnail (public, ~100 KB)
gis/scenes/<scene_id>/measurement/*.tiff   # full-res VV/VH, only when S3 keys are set
```

`scene.json` is written for every scene the moment the pre-download job runs,
so the demo can render footprints/previews offline with zero network.

## Serve the cache to the browser

The FastAPI backend (`backend/app/routers/scenes.py`) exposes the cache as a
zero-network catalog the frontend scene-browser page consumes:

```
GET /api/scenes                        # list (+ footprint, files, pixel summary)
GET /api/scenes/<id>                  # per-scene cached metadata
GET /api/scenes/<id>/footprint       # GeoJSON footprint
GET /api/scenes/<id>/preview.png     # thumbnail
GET /api/scenes/<id>/stats           # rasterio-proven window statistics
```

Run the backend (`cd backend && uvicorn app.main:app --reload`) and the
frontend (`cd frontend && npm install && npm run dev`, reaches it on
`http://localhost:8000` by default; override with `VITE_API_BASE_URL`).

## Notes

- CDSE retired the legacy `SENTINEL-1` collection id; the client tries the
  current `sentinel-1-grd` first and falls back for robustness
  (`CDSE_S1_COLLECTIONS` env).
- Avoid on-demand SAFE-bundle downloads (1-2 GB). Use the cache or the S3
  direct-read path above.
- See `../docs/accounts.md` for who owns which credential.

## GIBS daily optical browse (freshness fallback)

**What / why.** EOSDIS GIBS (Global Imagery Browse Services) serves **free,
global daily true-color browse imagery** with ~3 h latency. When CDSE has no
recent Sentinel-1 pass for a region (its revisit over a point is sparse, and
product latency is hours), GIBS still gives a picture that is at most ~3-5 h
old. This is the app's *guarantee that there is always a recent image* for the
Mumbai demo box.

**Client** (`gis/gibs_client.py`, only needs `httpx` + optional `python-dotenv`):

```python
from gis.gibs_client import GIBSTileClient

client = GIBSTileClient()
info = client.latest_imagery(bbox=(68.0, 17.0, 76.0, 23.0))  # west,south,east,north
print(info["date"], info["layer"], len(info["image_urls"]))   # tile list, ready to load
```

- `build_tile_url(base, layer, date, col, row, zoom, token=None)` builds a WMTS
  tile URL in the exact GIBS template
  (`.../{layer}/default/{DATE}/{Zoom}/{Row}/{Col}.jpg`).
- `tile_for_lonlat(lon, lat, zoom)` / `tiles_for_bbox(bbox, zoom)` implement the
  GIBS **EPSG:4326** grid (cols = `2*(zoom+1)`, square degree tiles).
- `latest_available(lon, lat, when, layers, lookback_days, zoom)` probes recent
  days (respecting the ~3 h browse latency) and returns the **newest** date/layer
  whose tile exists over the point.
- `latest_imagery(...)` returns a structured summary (`date`, `layer`,
  `freshness_hours`, `bbox`, `tile_count`, `image_urls`, `best`) or `None`.

**Config (`.env`, optional).** `GIBS_LAYERS` (comma-separated, order =
preference), `GIBS_ZOOM` (default 9), `GIBS_LOOKBACK_DAYS` (default 7),
`GIBS_TOKEN` (optional Earthdata Login token, appended as `?token=`).

**Probe:**

```bash
python scripts/probe_gibs.py                        # seeded Mumbai demo box
python scripts/probe_gibs.py --when 2024-01-15T05:00:00Z --lat 20 --lon 72
```

**Serve it:** the backend exposes `GET /api/imagery/current` (CDSE-first, GIBS
fallback), `GET /api/imagery/latest` (GIBS-only debug), and
`GET /api/imagery/hybrid` (composite SAR + NASA browse + EUMETSAT backdrop) —
see `backend/app/services/imagery_resolver.py`.

> GIBS browse tiles are **visual context only**, not analysis-grade. Oil-spill
> detection stays on Sentinel-1 SAR via CDSE. **No key is required** for the
> default corrected-reflectance layers.
