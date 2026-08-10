"""Unit tests for the SAR preprocessing pipeline (Task 3.2).

Fully offline: a small, deterministic, georeferenced GRD-like amplitude scene
(EPSG:32643) is synthesised in-memory/on-disk and pushed through the same
rasterio path a real SENTINEL-1 measurement would use.
"""
from __future__ import annotations

import numpy as np
import pytest
import rasterio
import rasterio.warp  # exposes rasterio.warp.transform
from rasterio.crs import CRS
from rasterio.transform import from_origin

from gis.raster_utils import (
    TILE_SIZE,
    apply_lee_filter,
    clip_percentiles,
    crop_tile,
    normalise_01,
    preprocess_scene_file,
    preprocess_scene_window,
    write_tile_uint8,
)

CRS_UTM = CRS.from_epsg(32643)


class SyntheticScene:
    """A deterministic, georeferenced synthetic GRD amplitude scene."""

    WIDTH = HEIGHT = 1200
    RES = 100.0  # metres per pixel -> ~120 km scene
    ORIGIN_X = 300_000.0
    ORIGIN_Y = 2_100_000.0

    def __init__(self, seed: int = 42) -> None:
        self.rng = np.random.default_rng(seed)
        self.band = self._make_band()

    def _make_band(self) -> np.ndarray:
        yy, xx = np.mgrid[0 : self.HEIGHT, 0 : self.WIDTH].astype(np.float64)
        # A synthetic land/sea gradient so a "coastline" is recognisable.
        land = np.clip((yy + 2.0 * np.sin(xx / 80.0)) / self.HEIGHT, 0.0, 1.0) * 90.0
        sea = 12.0 * np.ones((self.HEIGHT, self.WIDTH))
        base = sea + 80.0 * (land > 45.0)
        # A dark (low-backscatter) blob near the centre, like a slick.
        cy, cx = self.HEIGHT / 2.0, self.WIDTH / 2.0
        dist = (xx - cx) ** 2 + (yy - cy) ** 2
        blob = np.clip(1.0 - dist / (90.0**2), 0.0, 1.0) * 25.0
        amplitude = base - blob
        # Multiplicative speckle (the Lee filter should suppress this).
        amplitude *= 1.0 + 0.25 * self.rng.normal(size=base.shape)
        return np.clip(amplitude, 0.0, None)

    @property
    def transform(self):
        north = self.ORIGIN_Y + self.RES * self.HEIGHT
        return from_origin(self.ORIGIN_X, north, self.RES, self.RES)

    def center_lonlat(self) -> tuple[float, float]:
        x = self.ORIGIN_X + self.RES * self.WIDTH / 2.0
        y = self.ORIGIN_Y + self.RES * self.HEIGHT / 2.0
        lon, lat = rasterio.warp.transform(CRS_UTM, "EPSG:4326", [x], [y])
        return float(lat[0]), float(lon[0])

    def write(self, path, *, sigma0_db: float | None = None) -> None:
        profile = {
            "driver": "GTiff",
            "height": self.HEIGHT,
            "width": self.WIDTH,
            "count": 1,
            "dtype": "float32",
            "crs": CRS_UTM,
            "transform": self.transform,
        }
        with rasterio.open(str(path), "w", **profile) as dst:
            dst.write(self.band.astype(np.float32), 1)
            if sigma0_db is not None:
                dst.update_tags(sigma0_lut=float(sigma0_db))


# ---------------------------------------------------------------------------
# Lee speckle filter
# ---------------------------------------------------------------------------
def test_lee_filter_preserves_shape_and_denoises():
    image = np.random.default_rng(7).normal(size=(300, 300)) * 3.0 + 50.0
    filtered = apply_lee_filter(image, window_size=3)
    assert filtered.shape == image.shape
    assert filtered.flags.c_contiguous
    assert filtered.var() < image.var()

    flat = np.full((64, 64), 5.0)
    smoothed = apply_lee_filter(flat)
    assert smoothed.dtype == np.float64


def test_lee_filter_requires_2d_and_odd_window():
    with pytest.raises(ValueError):
        apply_lee_filter(np.ones((4, 4, 4)))
    with pytest.raises(ValueError):
        apply_lee_filter(np.ones((4, 4)), window_size=4)


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------
def test_clip_percentiles_clamps_tail():
    values = np.append(np.linspace(0.0, 100.0, 1000), [1_000_000.0])
    clipped = clip_percentiles(values)
    assert clipped.max() < 1_000_000.0
    assert clipped.min() >= 0.0


def test_normalise_01_scale_and_constant():
    arr = np.array([0.0, 10.0, 30.0])
    assert normalise_01(arr).tolist() == [0.0, 1 / 3, 1.0]
    assert np.all(normalise_01(np.full((3, 3), 7.0)) == 0.0)


# ---------------------------------------------------------------------------
# Crop tile
# ---------------------------------------------------------------------------
def test_crop_tile_returns_georeferenced_window(tmp_path):
    scene = SyntheticScene()
    path = tmp_path / "scene.tiff"
    scene.write(path)

    lat, lon = scene.center_lonlat()
    with rasterio.open(str(path)) as ds:
        array, bounds, profile = crop_tile(ds, lat=lat, lon=lon)

    assert array.shape == (TILE_SIZE, TILE_SIZE)
    assert np.isfinite(array).all()
    # The anomaly point must sit inside the returned footprint.
    west, south, east, north = bounds
    assert west <= lon <= east
    assert south <= lat <= north
    # The footprint centre must be near the anomaly (tolerant to the
    # UTM->WGS84 non-linearity across a ~5 km tile).
    assert abs((west + east) / 2 - lon) < 0.02
    assert abs((south + north) / 2 - lat) < 0.02
    assert profile["height"] == TILE_SIZE and profile["width"] == TILE_SIZE
    assert profile["transform"].to_gdal()[1] > 0  # x-resolution preserved


# ---------------------------------------------------------------------------
# Full pipeline: preprocess_scene_window / preprocess_scene_file
# ---------------------------------------------------------------------------
def test_preprocess_scene_window_produces_clean_512_tile(tmp_path):
    scene = SyntheticScene()
    path = tmp_path / "scene.tiff"
    scene.write(path)
    lat, lon = scene.center_lonlat()

    with rasterio.open(str(path)) as ds:
        tile = preprocess_scene_window(ds, lat=lat, lon=lon, scene_id="S1_TEST")

    assert tile.array.shape == (TILE_SIZE, TILE_SIZE)
    assert tile.array.dtype == np.float32
    assert tile.array.min() >= 0.0 and tile.array.max() <= 1.0 + 1e-6
    assert tile.calibration == "minmax"  # no sigma0 tags on the synthetic scene
    assert len(tile.bounds_wgs84) == 4
    # Consistency: the array's footprint must contain the anomaly point too.
    west, south, east, north = tile.bounds_wgs84
    assert west <= lon <= east and south <= lat <= north
    assert tile.shape == (TILE_SIZE, TILE_SIZE)
    assert tile.meta["height"] == TILE_SIZE


def test_preprocess_scene_file_sigma0_path_when_tags_present(tmp_path):
    scene = SyntheticScene()
    path = tmp_path / "scene.tiff"
    scene.write(path, sigma0_db=0.0)  # a 0 dB (linear 1.0) calibration LUT

    lat, lon = scene.center_lonlat()
    tile = preprocess_scene_file(path, lat=lat, lon=lon)
    assert tile.calibration == "sigma0"
    assert tile.array.shape == (TILE_SIZE, TILE_SIZE)
    assert tile.bounds_wgs84[0] <= lon <= tile.bounds_wgs84[2]


def test_pipeline_tile_keeps_signal_after_despeckle(tmp_path):
    scene = SyntheticScene()
    path = tmp_path / "scene.tiff"
    scene.write(path)
    lat, lon = scene.center_lonlat()

    with rasterio.open(str(path)) as ds:
        tile = preprocess_scene_window(ds, lat=lat, lon=lon)

    # The despeckled, normalised tile must stay finite and keep signal
    # (e.g. the coastline/slick contrast), never collapse to a flat 0 image.
    assert np.isfinite(tile.array).all()
    assert tile.array.std() > 0.0
    raw = scene.band  # sanity: the synthetic scene does contain speckle
    assert raw.var() > 100.0


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------
def test_write_tile_uint8_persists_georeferenced_file(tmp_path):
    scene = SyntheticScene()
    path = tmp_path / "scene.tiff"
    scene.write(path)
    lat, lon = scene.center_lonlat()

    tile = preprocess_scene_file(path, lat=lat, lon=lon, scene_id="S1A_TEST")
    out_dir = tmp_path / "tiles"
    out_path = write_tile_uint8(
        tile, output_dir=out_dir, scene_id="S1A_TEST", lat=lat, lon=lon
    )

    assert out_path.is_file()
    # Name pattern from the task: {scene_id}_{lat}_{lon}.tif
    assert out_path.name.startswith("S1A_TEST_")
    assert out_path.name.endswith(".tif")
    assert "_" in out_path.name

    with rasterio.open(str(out_path)) as ds:
        assert ds.count == 1
        assert ds.dtypes[0] == "uint8"
        assert (ds.height, ds.width) == (TILE_SIZE, TILE_SIZE)
        arr = ds.read(1)
        assert arr.dtype == np.uint8
        assert arr.min() >= 0 and arr.max() <= 255
        assert ds.crs == "EPSG:4326"
        tags = ds.tags()
        assert tags.get("scene_id") == "S1A_TEST"
        assert "bounds_wgs84" in tags
        assert tags.get("calibration") == "minmax"