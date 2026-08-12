"""Offline tests for ai/inference/oil_spill_segmenter.py (Task 3.3).

Covers the acceptance contract regardless of whether a pretrained checkpoint is
present:

* heuristic fallback produces the same output shape as the model,
* ``predict()`` returns a nonzero polygon + confidence on a preprocessed tile,
* the U-Net checkpoint path loads and predicts (exercised with a tiny synthetic
  checkpoint - the real swap-in is documented in ``ai/model_card.md``),
* polygon georeferencing through the tile's WGS84 bounds.
"""
from __future__ import annotations

import numpy as np
import pytest

from ai.inference.oil_spill_segmenter import (
    HeuristicSegmenter,
    Segmenter,
    SpillPrediction,
    mask_to_polygon,
    polygon_area_m2,
)
from ai.inference.preprocess_sar import prepare


def _blob_tile(size: int = 512, ri: float = 0.35) -> np.ndarray:
    """[[0,1] tile with a dark elliptical blob (oil-like low backscatter)."""
    y, x = np.mgrid[0:size, 0:size]
    base = 0.6 + 0.15 * np.sin(y / 17.0) * np.cos(x / 23.0)
    blob = np.clip(1.0 - ((x - 0.6 * size) / (ri * size)) ** 2
                   - ((y - 0.5 * size) / (0.35 * size)) ** 2, 0.0, 1.0)
    img = base * (1.0 - 0.9 * blob)
    rng = np.random.default_rng(7)
    return np.clip(img + rng.normal(0, 0.01, img.shape), 0.0, 1.0).astype(np.float32)


_BOUNDS = (72.0, 19.0, 72.1, 19.1)  # west, south, east, north of the tile


def test_heuristic_detects_dark_blob_and_predict_contract():
    seg = HeuristicSegmenter()
    tile01 = _blob_tile()
    mask, confidence = seg.predict(tile01)

    assert mask.shape == (512, 512)          # same output shape as the model
    assert mask.dtype == np.uint8
    assert set(np.unique(mask)).issubset({0, 255})
    assert mask.any() and mask.mean() > 0        # a real detection
    assert 0.0 <= confidence <= 1.0
    assert confidence > 0.5                       # clearly darker than cutoff


def test_heuristic_uniform_tile_is_empty():
    seg = HeuristicSegmenter()
    tile01 = np.full((512, 512), 0.6, dtype=np.float32)
    mask, confidence = seg.predict(tile01)
    assert mask.shape == (512, 512)
    assert not mask.any()
    assert confidence == 0.0


def test_segmenter_predict_full_contract():
    # Segmenter without a checkpoint -> heuristic fallback (demo never dies).
    segmenter = Segmenter.load()
    assert segmenter.uses_fallback

    tile01 = _blob_tile()
    pred: SpillPrediction = segmenter.predict(tile01, _BOUNDS)

    assert isinstance(pred.mask, np.ndarray) and pred.mask.shape == (512, 512)
    assert pred.mask.dtype == np.uint8
    assert 0.0 <= pred.confidence <= 1.0
    assert pred.used_fallback is True
    assert pred.has_slick is True                          # nonzero polygon
    assert pred.polygon is not None
    assert pred.polygon_wkt.startswith("POLYGON")
    assert pred.geojson["type"] == "Polygon"
    assert pred.area_m2 is not None and pred.area_m2 > 0

    # Polygon sits inside the tile bounds.
    x, y = pred.polygon.exterior.coords.xy
    assert min(x) >= _BOUNDS[0] - 1e-6 and max(x) <= _BOUNDS[2] + 1e-6
    assert min(y) >= _BOUNDS[1] - 1e-6 and max(y) <= _BOUNDS[3] + 1e-6


def test_polygon_georeference_maps_pixels_to_bounds():
    size = 512
    mask = np.zeros((size, size), dtype=np.uint8)
    mask[192:320, 256:384] = 255  # centered-ish box

    poly = mask_to_polygon(mask, _BOUNDS)
    assert poly is not None
    cx_deg = (min(x for x, _ in poly.exterior.coords)
              + max(x for x, _ in poly.exterior.coords)) / 2.0
    cy_deg = (min(y for _, y in poly.exterior.coords)
              + max(y for _, y in poly.exterior.coords)) / 2.0
    # center col = 320 of 512 -> lon scale 0.1/512 -> offset 0.0625
    np.testing.assert_allclose(cx_deg, 72.0 + 0.0625, atol=1e-3)
    # center row = 256 of 512 -> lat = north - 0.5*0.1
    np.testing.assert_allclose(cy_deg, 19.1 - 0.05, atol=1e-3)

    area = polygon_area_m2(poly, lat_ref=_BOUNDS[1])
    assert area > 0


def test_model_path_loads_and_predicts_same_shape():
    import torch

    from ai.inference.unet import UNet

    # Tiny deterministic synthetic checkpoint: memorise a dark blob so the
    # model path is *exercised* (not faked as 'the pretrained model').
    torch.manual_seed(0)
    model = UNet(n_channels=3, n_classes=2, base=8)
    opt = torch.optim.Adam(model.parameters(), lr=1e-2)
    lossf = torch.nn.CrossEntropyLoss()

    inputs, targets = [], []
    for cy, cx in ((0.4, 0.4), (0.6, 0.6), (0.5, 0.3), (0.3, 0.7)):
        t = _blob_tile(64, ri=0.28)
        m, _ = HeuristicSegmenter().predict(t)
        inputs.append(prepare(t, size=64))
        targets.append(torch.from_numpy(m > 0).long().unsqueeze(0))
    inputs_t = torch.stack([torch.from_numpy(i).permute(2, 0, 1) for i in inputs])
    targets_t = torch.cat(targets, dim=0)

    for _ in range(40):
        opt.zero_grad()
        logits = model(inputs_t)
        loss = lossf(logits, targets_t)
        loss.backward()
        opt.step()

    ckpt = model.__class__.__name__
    # Save via a real path so Segmenter.load exercises the file path.
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "synthetic_unet.pt"
        torch.save(model.state_dict(), path)
        segmenter = Segmenter.load(path, n_channels=3, n_classes=2, base=8)
        assert not segmenter.uses_fallback
        assert segmenter.model_name == "unet"

        tile01 = _blob_tile()
        pred = segmenter.predict(tile01, _BOUNDS)
        assert pred.mask.shape == (512, 512)
        assert 0.0 <= pred.confidence <= 1.0
        assert pred.model_name == "unet"

    del model, _  # keep linters quiet re: ckpt
    assert ckpt  # silence unused


def test_missing_checkpoint_falls_back_and_require_raises():
    seg = Segmenter.load(checkpoint="ai/models/does_not_exist.pt")
    assert seg.uses_fallback
    with pytest.raises(FileNotFoundError):
        Segmenter.load(
            checkpoint="ai/models/does_not_exist.pt", require_checkpoint=True
        )


def test_model_exception_falls_back_to_heuristic():
    class _Boom:
        name = "boom"

        def predict(self, prepared):
            raise RuntimeError("model exploded")

    segmenter = Segmenter(_Boom())
    tile01 = _blob_tile()
    pred = segmenter.predict(tile01, _BOUNDS)
    assert pred.used_fallback is True
    assert pred.model_name == "heuristic"
    assert pred.mask.shape == (512, 512)
    assert pred.has_slick


def test_predict_accepts_tile_path(tmp_path):
    import rasterio
    from rasterio.transform import from_bounds

    img = (_blob_tile() * 255).astype(np.uint8)
    path = tmp_path / "blob.tif"
    profile = {
        "driver": "GTiff",
        "height": 512,
        "width": 512,
        "count": 1,
        "dtype": "uint8",
        "crs": "EPSG:4326",
        "transform": from_bounds(*_BOUNDS, 512, 512),
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(img, 1)

    segmenter = Segmenter.load()
    pred = segmenter.predict(None, _BOUNDS, tile_path=path)
    assert pred.mask.shape == (512, 512)
    assert pred.has_slick
    assert pred.geojson["type"] == "Polygon"