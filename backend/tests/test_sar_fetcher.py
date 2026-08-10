"""Offline tests for the SAR fetch + preprocessing service (Task 3.2).

A fabricated Sentinel scene cache (scene.json + measurement TIFF) is created
under a temporary directory, so the whole cached-scene path runs with zero
network and zero CDSE credentials.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
import rasterio
import rasterio.warp  # exposes rasterio.warp.transform
from rasterio.crs import CRS
from rasterio.transform import from_origin

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.services import sar_fetcher  # noqa: E402

CRS_UTM = CRS.from_epsg(32643)
SCENE_ID = "S1A_IW_GRDH_1SDV_20240115T043000_DEMO"
RES = 100.0
WIDTH = HEIGHT = 1200
ORIGIN_X = 300_000.0
ORIGIN_Y = 2_100_000.0


def _write_scene_tiff(path) -> None:
    rng = np.random.default_rng(1)
    yy = np.mgrid[0:HEIGHT, 0:WIDTH][0].astype(np.float64)
    base = 15.0 + 60.0 * (yy > HEIGHT / 2.0)
    amplitude = np.clip(base * (1.0 + 0.2 * rng.normal(size=base.shape)), 0.0, None)
    profile = {
        "driver": "GTiff",
        "height": HEIGHT,
        "width": WIDTH,
        "count": 1,
        "dtype": "float32",
        "crs": CRS_UTM,
        "transform": from_origin(ORIGIN_X, ORIGIN_Y + RES * HEIGHT, RES, RES),
    }
    with rasterio.open(str(path), "w", **profile) as dst:
        dst.write(amplitude.astype(np.float32), 1)


def _scene_latlon() -> tuple[float, float]:
    x = ORIGIN_X + RES * WIDTH / 2.0
    y = ORIGIN_Y + RES * HEIGHT / 2.0
    lon, lat = rasterio.warp.transform(CRS_UTM, "EPSG:4326", [x], [y])
    return float(lat[0]), float(lon[0])


@pytest.fixture()
def fake_cache(tmp_path):
    """A minimal ``gis/scenes``-style cache with one cached scene."""
    root = tmp_path / "scenes"
    (root / SCENE_ID / "measurement").mkdir(parents=True)
    _write_scene_tiff(
        root / SCENE_ID / "measurement" / "s1a-iw-grd-vv-20240115t043000-001.tiff"
    )
    meta = {
        "id": SCENE_ID,
        "title": SCENE_ID,
        "acquisition_time": "2024-01-15T05:00:00Z",
        "footprint": {"type": "Polygon", "coordinates": []},
    }
    (root / SCENE_ID / "scene.json").write_text(json.dumps(meta), encoding="utf-8")
    return root


def test_preprocess_cached_scene_returns_contract(fake_cache, tmp_path):
    lat, lon = _scene_latlon()
    result = sar_fetcher.preprocess_cached_scene(
        SCENE_ID,
        lat,
        lon,
        persist=False,
        output_dir=tmp_path / "tiles",
        cache_root=fake_cache,
    )

    assert result["scene_id"] == SCENE_ID
    array = result["array"]
    assert len(array) == 512
    assert all(len(row) == 512 for row in array)
    flat = np.asarray(array, dtype=np.float64)
    assert flat.min() >= 0.0 and flat.max() <= 1.0 + 1e-6

    west, south, east, north = result["bounds_wgs84"]
    assert west <= lon <= east and south <= lat <= north

    assert result["calibration"] == "minmax"
    assert result["shape"] == [512, 512]
    assert "tile_path" not in result  # persist=False


def test_preprocess_cached_scene_persists_uint8_tile(fake_cache, tmp_path):
    lat, lon = _scene_latlon()
    result = sar_fetcher.preprocess_cached_scene(
        SCENE_ID,
        lat,
        lon,
        persist=True,
        output_dir=tmp_path / "tiles",
        cache_root=fake_cache,
    )

    tile_path = result["tile_path"]
    assert tile_path  # present because persist=True

    with rasterio.open(tile_path) as ds:
        assert ds.count == 1
        assert ds.dtypes[0] == "uint8"
        assert (ds.height, ds.width) == (512, 512)
        arr = ds.read(1)
        assert arr.dtype == np.uint8
        assert arr.min() >= 0 and arr.max() <= 255


def test_find_scene_folder_offline(tmp_path):
    root = tmp_path / "scenes"
    (root / "KEPT_SCENE").mkdir(parents=True)

    assert sar_fetcher._find_scene_folder("KEPT_SCENE", cache_root=root) is not None
    assert sar_fetcher._find_scene_folder("MISSING_SCENE", cache_root=root) is None