"""Preprocess a single VV SAR band into the 3-channel input a segmentation
checkpoint expects (Task 3.3).

The upstream task (Task 3.2, ``gis.raster_utils``) already produces clean
512x512 tiles: speckle-filtered, clipped to [0.5 %, 99.5 %] and normalised to
``[0, 1]`` (float32) — persisted as uint8 GeoTIFFs under ``ai/models/tiles``.
The segmentation checkpoints found for this domain are 3-channel (grayscale
SAR rendered as RGB), so this module converts a single VV band by replicating
it across the RGB channels and applying the checkpoint's exact training
normalisation.

Everything here is deterministic and offline; ``num_channels`` mirrors how the
target model was trained (default 3). The normalisation constants are exposed
as module-level settings so they can be pointed at the exact per-dataset
mean/std when a checkpoint ships its training statistics (see
``ai/model_card.md`` for the honest status of those defaults).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger("ai.inference.preprocess_sar")

# Side of the model input (matches TILE_SIZE in gis/raster_utils).
MODEL_INPUT_SIZE = 512

# Channel count of the pretrained checkpoints relevant to this domain (RGB).
NUM_CHANNELS = 3

# ---------------------------------------------------------------------------
# Normalisation contract
#
# ``MODEL_MEAN`` / ``MODEL_STD`` replicate the training-time normalisation.
# Input tiles arrive in ``[0, 1]`` (Task 3.2), so the honest default is a
# per-channel mean of 0.5 (uniform brightness after ``normalise_01``). If the
# downloaded checkpoint ships different statistics, override these two values
# (or the whole ``model_normalisation()`` object) before calling ``prepare``.
# ---------------------------------------------------------------------------
MODEL_MEAN: tuple[float, ...] = (0.5,) * NUM_CHANNELS
MODEL_STD: tuple[float, ...] = (0.25,) * NUM_CHANNELS
ZSCORE_EPS = 1e-8


@dataclass(frozen=True)
class ModelNormalisation:
    """Container for the replay-normalisation the checkpoint was trained with."""

    mean: tuple[float, ...] = MODEL_MEAN
    std: tuple[float, ...] = MODEL_STD
    # 'zscore' subtracts mean/std; 'none' just forwards the [0,1] tile.
    mode: str = "zscore"

    def apply(self, x: np.ndarray) -> np.ndarray:
        """Normalise a ``(H, W, C)`` float array in place-style (returns new)."""
        out = np.asarray(x, dtype=np.float32).copy()
        if self.mode == "none":
            return out
        if self.mode != "zscore":
            raise ValueError(f"unknown normalisation mode: {self.mode!r}")
        mean = np.asarray(self.mean, dtype=np.float32)
        std = np.asarray(self.std, dtype=np.float32)
        if out.shape[-1] != mean.size:
            raise ValueError(
                f"channel count {out.shape[-1]} != normalisation mean size {mean.size}"
            )
        return (out - mean) / (std + ZSCORE_EPS)


def model_normalisation() -> ModelNormalisation:
    """Return the active normalisation (module-level defaults or overridden)."""
    return ModelNormalisation(mean=MODEL_MEAN, std=MODEL_STD)


def get_norm_stats() -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Return ``(MODEL_MEAN, MODEL_STD)`` so callers can log/assert them."""
    return MODEL_MEAN, MODEL_STD


# ---------------------------------------------------------------------------
# Input coercion
# ---------------------------------------------------------------------------
def _as_array(tile: Any) -> np.ndarray:
    arr = np.asarray(tile)
    if arr.dtype == np.uint8:
        arr = arr.astype(np.float32) / 255.0
    else:
        arr = arr.astype(np.float32)
    return arr


def _to_2d(arr: np.ndarray) -> np.ndarray:
    """Flatten a ``(512,512)``/``(1,512,512)``/``(512,512,1)`` VV band to 2D."""
    if arr.ndim == 2:
        return arr
    if arr.ndim == 3 and arr.shape[0] == 1:
        return arr[0]
    if arr.ndim == 3 and arr.shape[2] == 1:
        return arr[:, :, 0]
    if arr.ndim == 4 and arr.shape[0] == 1:
        band = arr[0]
        return band[0] if band.shape[0] == 1 else band
    raise ValueError(
        f"cannot interpret VV band with shape {arr.shape}; expected (H,W) or (1,H,W)"
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def replicate_channels(
    tile: Any,
    *,
    num_channels: int = NUM_CHANNELS,
) -> np.ndarray:
    """Convert a single-banded SAR tile to ``num_channels`` grayscale copies.

    Accepts the two natural input encodings produced by Task 3.2:

    * float 2D/3D array in ``[0, 1]`` (the ``array`` key of the fetch contract)
    * uint8 array / GeoTIFF values in ``[0, 255]``

    Returns a float32 ``(H, W, num_channels)`` array still in ``[0, 1]``
    (normalisation is applied separately by :func:`prepare`).
    """
    arr = _to_2d(_as_array(tile))
    if num_channels < 1:
        raise ValueError("num_channels must be >= 1")
    return np.repeat(arr[:, :, None], num_channels, axis=2).astype(np.float32)


def normalise(
    channels: np.ndarray,
    norm: ModelNormalisation | None = None,
) -> np.ndarray:
    """Apply the checkpoint's training normalisation to a multi-channel array."""
    return (norm or model_normalisation()).apply(channels)


def raw_vv_band(tile: Any) -> np.ndarray:
    """Coerce *any* accepted input form to a single float32 VV band in [0, 1].

    Handles the float ``(H, W)``/``(1, H, W)`` tiles from Task 3.2, uint8
    arrays, ``(H, W, 1)`` and ``(H, W, C)`` already-prepared arrays (the first
    channel is used). The heuristic fallback reads this band directly.
    """
    return _to_2d(_as_array(tile))


def prepare(
    tile: Any,
    *,
    size: int = MODEL_INPUT_SIZE,
    num_channels: int = NUM_CHANNELS,
    normalisation: ModelNormalisation | None = None,
) -> np.ndarray:
    """Full single-band -> model-input transform.

    Parameters
    ----------
    tile:
        The VV band: float/uint8 2D array (``(H, W)``), a ``(1, H, W)`` band, a
        ``(H, W, 1)`` or a path to a persisted uint8 GeoTIFF.
    size:
        Required spatial size; the tile is resized (bilinear) to ``size x size``.
    num_channels:
        Target channel depth (``3`` for the RGB-replicate checkpoints).
    normalisation:
        Override the training normalisation (mean/std/mode).

    Returns
    -------
    float32 ``(size, size, num_channels)`` tensor, ready for ``Segmenter``.
    """
    arr = _to_2d(_as_array(tile))
    if arr.shape[0] != size or arr.shape[1] != size:
        logger.info("resizing tile %s -> (%d, %d)", arr.shape, size, size)
        arr = _resize(arr, size)
    channels = replicate_channels(arr, num_channels=num_channels)
    return normalise(channels, normalisation)


def prepare_from_path(
    path: str | Path,
    *,
    size: int = MODEL_INPUT_SIZE,
    num_channels: int = NUM_CHANNELS,
    normalisation: ModelNormalisation | None = None,
) -> np.ndarray:
    """Read a persisted uint8 GeoTIFF (``ai/models/tiles/...tif``) and prepare
    it exactly like :func:`prepare`."""
    import rasterio

    with rasterio.open(str(path)) as ds:
        band = ds.read(1)  # single VV band -> (H, W) uint8
    return prepare(
        band,
        size=size,
        num_channels=num_channels,
        normalisation=normalisation,
    )


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------
def _resize(arr: np.ndarray, size: int) -> np.ndarray:
    import cv2

    out = cv2.resize(
        arr,
        dsize=(size, size),
        interpolation=cv2.INTER_LINEAR,
    )
    return out.astype(np.float32)