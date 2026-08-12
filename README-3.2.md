# Task 3.2 — SAR GRD Preprocessing

This branch turns a raw SENTINEL-1 GRD scene into a **clean, model-ready
512×512 tile centred on an anomaly**, plus the tile's **WGS84 bounds** so the
segmentation model (Task 3.3) and the map overlay (Task 6.3) can georeference
results.

## Pipeline (in order)

1. Read the VV band from the scene (`rasterio`).
2. Sigma-nought calibration when the source exposes calibration params,
   otherwise plain min-max normalisation.
3. Lee speckle filter (`scipy.ndimage.uniform_filter`, 3×3).
4. Crop a 512×512 tile centred on the anomaly point (the WGS84 point is
   reprojected into the scene CRS first).
5. Clip to `[0.5 %, 99.5 %]` percentiles, normalise to `[0, 1]`.
6. Return **both** the float array **and** the crop's WGS84 bounds
   (`west, south, east, north`).
7. Persist a uint8 GeoTIFF to `ai/models/tiles/{scene_id}_{lat}_{lon}.tif`
   (`*` is avoided because it is illegal in filenames on Windows).

## Files

| File | What it is |
|---|---|
| `gis/raster_utils.py` | The whole preprocessing pipeline (`preprocess_scene_window`, `preprocess_scene_file`), plus `crop_tile`, `apply_lee_filter`, `clip_percentiles`, `normalise_01`, `write_tile_uint8`. `crop_tile` crops **first**, so the returned bounds are the exact footprint of the model tile. |
| `backend/app/services/sar_fetcher.py` | Orchestrator: resolves a cached (or streamed) GRD scene, runs the pipeline, returns the emitter/consumer dict and persists the uint8 tile. |
| `gis/tests/test_raster_utils.py` | 9 offline tests over a synthetic georeferenced GRD TIFF. |
| `backend/tests/test_sar_fetcher.py` | 3 offline tests against a fabricated scene cache. |
| `scripts/probe_sar.py` | Live probe: preprocess a cached scene, print bounds + tile path for the visual coastline check. |

## Emitter / consumer contract

`fetch_and_preprocess(...)` / `preprocess_cached_scene(...)` return a dict:

```json
{
  "scene_id": "S1A_IW_GRDH_1SDV_...",
  "array": [[0.0, 0.1, ...], ...],
  "bounds_wgs84": [73.0, 19.0, 73.1, 19.1],
  "calibration": "sigma0",
  "shape": [512, 512],
  "tile_path": "ai/models/tiles/S1A_..._20240115t043000-001_19.52984_73.66565.tif"
}
```

`bounds_wgs84` is `[west, south, east, north]` of the tile footprint — the
value the Leaflet map overlay uses to draw the spill polygon in the right
place.

## Quick start

```bash
# 1. Dependencies
pip install -r gis/requirements.txt

# 2. Seed/verify a local cached scene (offline preprocessing target)
python -m gis.prefetch_demo --scenes 4
python scripts/verify_cache.py

# 3. Preprocess one cached scene at an anomaly point
python scripts/probe_sar.py --scene-id <SCENE_ID> --lat 19.52 --lon 73.66

# 4. Run the tests (fully offline)
python -m pytest gis/tests/test_raster_utils.py backend/tests/test_sar_fetcher.py -q
```

## Acceptance criteria mapping

- **One cached scene produces a clean speckle-filtered tile** — exercised by
  `backend/tests/test_sar_fetcher.py` against a fabricated `gis/scenes`-style
  cache, and `gis/tests/test_raster_utils.py` against a synthetic GRD TIFF.
- **WGS84 bounds match the actual scene footprint** — `crop_tile` crops first
  and returns the footprint of the array the model sees; tests assert the
  anomaly point lies inside the returned bounds.
- **Tile is 512×512 uint8 normalised [0, 255]** — guaranteed by construction,
  asserted in both test files (`uint8`, `(512, 512)`, values in `[0, 255]`).