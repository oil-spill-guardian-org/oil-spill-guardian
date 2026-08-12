"""Offline tests for ai/inference/preprocess_sar.py (Task 3.3)."""
from __future__ import annotations

import numpy as np

from ai.inference.preprocess_sar import (
    MODEL_MEAN,
    MODEL_STD,
    prepare,
    prepare_from_path,
    replicate_channels,
)


def test_replicate_channels_float01():
    tile = np.linspace(0.0, 1.0, 16 * 16).reshape(16, 16).astype(np.float32)
    out = replicate_channels(tile)
    assert out.shape == (16, 16, 3)
    assert out.dtype == np.float32
    for c in range(3):
        np.testing.assert_array_equal(out[:, :, c], tile)


def test_replicate_channels_uint8_band_shape():
    tile = np.zeros((1, 8, 8), dtype=np.uint8)
    tile[0, 2:6, 2:6] = 128
    out = replicate_channels(tile)
    assert out.shape == (8, 8, 3)
    np.testing.assert_allclose(out[3, 3, :], 128 / 255.0, atol=1e-6)


def test_prepare_zscore_uses_model_stats():
    tile = np.full((32, 32), 0.75, dtype=np.float32)
    out = prepare(tile, size=32)
    assert out.shape == (32, 32, 3)
    exp = (0.75 - MODEL_MEAN[0]) / MODEL_STD[0]
    np.testing.assert_allclose(out, exp, atol=1e-6)


def test_prepare_resizes():
    tile = np.zeros((16, 16), dtype=np.float32)
    out = prepare(tile, size=32)
    assert out.shape == (32, 32, 3)


def test_prepare_normalisation_none():
    from ai.inference.preprocess_sar import ModelNormalisation

    tile = np.full((16, 16), 0.9, dtype=np.float32)
    out = prepare(tile, size=16, normalisation=ModelNormalisation(mode="none"))
    np.testing.assert_allclose(out[..., 0], 0.9)


def test_prepare_from_path(tmp_path):
    import rasterio
    from rasterio.transform import from_bounds

    arr = (np.random.default_rng(0).random((64, 64), dtype=np.float32) * 255).astype(
        np.uint8
    )
    path = tmp_path / "tile.tif"
    profile = {
        "driver": "GTiff",
        "height": 64,
        "width": 64,
        "count": 1,
        "dtype": "uint8",
        "crs": "EPSG:4326",
        "transform": from_bounds(72.0, 19.0, 72.1, 19.1, 64, 64),
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(arr, 1)
    out = prepare_from_path(path, size=32)
    assert out.shape == (32, 32, 3)
    assert out.dtype == np.float32