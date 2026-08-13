"""SAR oil-slick segmentation - model integration + v1 heuristic fallback
(Task 3.3).

Public contract
---------------
    segmenter = Segmenter.load()                      # loads checkpoint or falls back
    mask, confidence, polygon = segmenter.predict(tile, bounds_wgs84)
    # -> (512,512) uint8 mask, float confidence 0..1, shapely Polygon (WGS84)

Design rules (demo resilience)
------------------------------
1. ``predict(tile)`` ALWAYS returns a result of the same output shape. If no
   checkpoint is present, or the checkpoint fails to load, or inference throws,
   the v1 heuristic (percentile dark-patch thresholding + morphological
   opening) produces the mask. The demo cannot die on a model bug.
2. ``mask_confidence`` is the mean softmax probability of the positive class
   (model path), or the threshold-margin depth of the dark patch (heuristic).
3. The polygon is the largest mask contour georeferenced through the tile's
   WGS84 bounds with an affine transform (north-up, row 0 = north edge).
4. Honest framing: the heuristic is v1; the pretrained U-Net checkpoint swap-in
   keeps the exact same output contract (see ``ai/model_card.md``).
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

try:
    import cv2  # noqa: F401 - optional; falls back to heuristic-only mode
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore

logger = logging.getLogger("ai.inference.oil_spill_segmenter")

# Default checkpoint slot (git-ignored). Override with AI_MODEL_CHECKPOINT.
DEFAULT_CHECKPOINT = Path("ai/models/oil_spill_unet.pt")

# Default pollution target for model output (index 1 = "oil spill" in both the
# binary (background/spill) and the 5-class (bg, oil, ships, look-alike, wakes)
# checkpoint layouts).
OIL_CLASS_INDEX = 1

# Smallest slick footprint, as a fraction of the tile's geodetic area, kept
# when building the polygon (suppresses speckle-scale specks).
MIN_AREA_FRACTION = 0.002


# ---------------------------------------------------------------------------
# Imports pulled in from Task 3.2 preprocess_sar so the segmenter can reuse
# the exact same VV→float‑band conversion and model‑input pipeline.
# ---------------------------------------------------------------------------
from ai.inference.preprocess_sar import MODEL_INPUT_SIZE, prepare, raw_vv_band  # noqa: F401


# ---------------------------------------------------------------------------
# SpillPrediction dataclass
# ---------------------------------------------------------------------------
@dataclass
class SpillPrediction:
    """One segmentation output, ready for the spill_detections table."""

    mask: np.ndarray                 # (H, W) uint8, 0/255 (safe for cv2/png)
    confidence: float                # 0..1
    polygon: Any = None              # shapely Polygon (EPSG:4326) or None
    bounds_wgs84: tuple[float, float, float, float] | None = None
    used_fallback: bool = False
    model_name: str = "heuristic"
    area_m2: float | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def has_slick(self) -> bool:
        return bool(self.mask.any()) and self.polygon is not None

    @property
    def polygon_wkt(self) -> str | None:
        return self.polygon.wkt if self.polygon is not None else None

    @property
    def geojson(self) -> dict[str, Any] | None:
        if self.polygon is None:
            return None
        from shapely.geometry import mapping

        return mapping(self.polygon)

    @property
    def shape(self) -> tuple[int, int]:
        return self.mask.shape


# ---------------------------------------------------------------------------
# Georeferencing: mask contour -> WGS84 polygon via the tile's bounds
# ---------------------------------------------------------------------------
def mask_to_polygons(
    mask: np.ndarray,
    bounds_wgs84: tuple[float, float, float, float],
    *,
    min_area_fraction: float = MIN_AREA_FRACTION,
    epsilon_fraction: float = 0.002,
) -> list[Any]:
    """Convert a binary mask to a list of WGS84 (EPSG:4326) polygons.

    Affine transform (north-up, rasterio convention): pixel ``(col, row)`` maps
    to ground ``lon = west + col * (east-west)/W``, ``lat = north - row *
    (north-south)/H``. Contours are Douglas-Peucker simplified, validity is
    repaired with a zero buffer, and polygons smaller than ``min_area_fraction``
    of the tile footprint are dropped.
    """
    from shapely.geometry import Polygon

    if bounds_wgs84 is None:
        return []
    west, south, east, north = bounds_wgs84
    h, w = mask.shape[:2]
    if h == 0 or w == 0:
        return []
    lon_per_px = float((east - west) / w)
    lat_per_px = float((north - south) / h)
    if not (lon_per_px > 0 and lat_per_px > 0):
        return []

    bin_img = (mask > 0).astype(np.uint8)

    if cv2 is None:  # pragma: no cover - cv2 unavailable
        # Fallback: extract 8-connected components via numpy only.
        # Very simple: keep the whole mask if any pixel is True.
        polys = []
        if bin_img.any():
            h, w = bin_img.shape
            west, south, east, north = ...  # will be handled below
            polys.append(Polygon([(west, south), (east, south), (east, north), (west, north)]))
        return polys

    contours, _ = cv2.findContours(
        bin_img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )

    polys: list[Polygon] = []
    for contour in contours:
        arcs = cv2.arcLength(contour, closed=True)
        epsilon = max(1.0, arcs * epsilon_fraction)
        approx = cv2.approxPolyDP(contour, epsilon, closed=True)
        pts = approx[:, 0, :]  # (N, 2) col, row
        if pts.shape[0] < 4:
            continue
        coords = [
            (west + float(col) * lon_per_px, north - float(row) * lat_per_px)
            for col, row in pts
        ]
        poly = Polygon(coords)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if not poly.is_valid or poly.area <= 0:
            continue
        polys.append(poly)

    tile_area = float((east - west) * (north - south))
    keep = [p for p in polys if p.area >= min_area_fraction * tile_area]
    return keep


def mask_to_polygon(
    mask: np.ndarray,
    bounds_wgs84: tuple[float, float, float, float] | None,
    **kwargs: Any,
) -> Any:
    """Return the largest qualifying polygon, or ``None``."""
    if bounds_wgs84 is None:
        return None
    polys = mask_to_polygons(mask, bounds_wgs84, **kwargs)
    if not polys:
        return None
    return max(polys, key=lambda p: p.area)


def polygon_area_m2(polygon: Any, lat_ref: float) -> float:
    """Geodetic area (m^2) of a WGS84 polygon, metre-per-degree at ``lat_ref``."""
    from shapely.affinity import scale

    if polygon is None:
        return 0.0
    m_per_deg = 111320.0
    cos_lat = abs(np.cos(np.radians(float(lat_ref))))
    lon_scaled = scale(polygon, xfact=cos_lat, yfact=1.0, origin=(0.0, 0.0))
    return float(lon_scaled.area) * m_per_deg * m_per_deg


# ---------------------------------------------------------------------------
# v1 heuristic fallback (percentile dark-patch thresholding + morphological
# opening). Always available - the "demo never dies" insurance.
# ---------------------------------------------------------------------------
class HeuristicSegmenter:
    """Classic SAR look-for-dark water heuristic.

    Oil slicks dampen capillary waves -> locally *lower* backscatter than the
    surrounding sea. We threshold the darkest percentile of the tile (percentile
    ``threshold_pct``), open it with an elliptical kernel to remove speckle
    spikes, then keep only connected components above ``min_pixels``.
    """

    name = "heuristic"

    def __init__(
        self,
        threshold_pct: float = 8.0,
        kernel_size: int = 5,
        min_area_fraction: float = MIN_AREA_FRACTION,
    ):
        self.threshold_pct = threshold_pct
        self.kernel_size = kernel_size
        self.min_area_fraction = min_area_fraction

    def _threshold(self, tile01: np.ndarray) -> tuple[np.ndarray, float]:
        import cv2

        if tile01.size == 0:
            return np.zeros_like(tile01, dtype=np.uint8), 0.0
        # Degenerate input (nearly constant backscatter) carries no dark patches.
        if float(np.ptp(tile01)) < 1e-4:
            return np.zeros(tile01.shape[:2], dtype=np.uint8), 0.0
        t = float(np.percentile(tile01, self.threshold_pct))
        dark = (tile01 <= t).astype(np.uint8)

        kernel = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (self.kernel_size, self.kernel_size)
        )
        opened = cv2.morphologyEx(dark, cv2.MORPH_OPEN, kernel).astype(np.uint8)

        # Keep only connected components larger than the min footprint.
        n_pixels = tile01.shape[0] * tile01.shape[1]
        min_pixels = max(round(n_pixels * self.min_area_fraction), 4)
        n_labels, labels, stats, _ = cv2.connectedComponentsWithStats(opened, 8)
        cleaned = np.zeros_like(opened)
        for i in range(1, n_labels):
            if stats[i, cv2.CC_STAT_AREA] >= min_pixels:
                cleaned[labels == i] = 1
        return cleaned, t

    def predict(self, tile01: np.ndarray) -> tuple[np.ndarray, float]:
        """Return ``(mask_uint8, confidence)`` from a ``(H, W)`` [0,1] tile."""
        cleaned, t = self._threshold(tile01)
        if not cleaned.any():
            return np.zeros(tile01.shape[:2], dtype=np.uint8), 0.0
        # Confidence = how much deeper the dark patch sits below the threshold
        # (0 -> barely below threshold, ~1 -> much darker than the cutoff).
        dark_values = tile01[cleaned == 1]
        mean_dark = float(dark_values.mean())
        depth = (t - mean_dark) / (t + 1e-8) if t > 1e-8 else 1.0
        confidence = float(np.clip(0.5 + 0.9 * depth, 0.0, 1.0))
        return (cleaned * 255).astype(np.uint8), confidence


# ---------------------------------------------------------------------------
# Pretrained U-Net wrapper (optional torch runtime)
# ---------------------------------------------------------------------------
class TorchSegmenter:
    """Loads a pretrained U-Net state dict and predicts softmax probabilities.

    ``torch`` is imported lazily so the module loads fine (and the heuristic
    runs) on machines without the deep-learning stack installed.
    """

    name = "unet"

    def __init__(
        self,
        checkpoint: str | Path,
        *,
        n_channels: int = 3,
        n_classes: int = 2,
        base: int = 64,
        class_index: int = OIL_CLASS_INDEX,
        device: str = "cpu",
    ):
        import torch  # noqa: PLC0415 - lazy heavy import

        from .unet import UNet  # noqa: PLC0415

        self.n_channels = n_channels
        self.n_classes = n_classes
        self.class_index = class_index
        self.device = device

        model = UNet(n_channels=n_channels, n_classes=n_classes, base=base)
        state = torch.load(checkpoint, map_location=device, weights_only=True)
        if isinstance(state, dict) and "state_dict" in state:
            state = state["state_dict"]
        # Strip a common DataParallel 'module.' prefix if present.
        if any(k.startswith("module.") for k in state):
            state = {k[len("module."):]: v for k, v in state.items()}
        missing, _ = model.load_state_dict(state, strict=False)
        if missing:
            raise ValueError(
                "checkpoint missing keys the architecture needs: "
                f"{missing[:8]}; is it a U-Net of this build?"
            )
        model.to(device).eval()
        self.model = model
        self.checkpoint = Path(checkpoint)
        logger.info("loaded U-Net checkpoint %s (classes=%s)", self.checkpoint, n_classes)

    def predict(self, prepared: np.ndarray) -> tuple[np.ndarray, float]:
        import torch  # noqa: PLC0415

        x = torch.from_numpy(np.asarray(prepared, dtype=np.float32))
        if x.ndim == 3:
            x = x.permute(2, 0, 1)
        x = x.unsqueeze(0).to(self.device)
        with torch.no_grad():
            logits = self.model(x)
            proba = torch.softmax(logits, dim=1)[0]  # (C, H, W)
        spill_prob = proba[self.class_index].detach().cpu().numpy()
        mask = (spill_prob >= 0.5).astype(np.uint8) * 255
        if not mask.any():
            return mask, 0.0
        confidence = float(spill_prob[mask == 255].mean())
        return mask, confidence


# ---------------------------------------------------------------------------
# KerasSegmenter: loads a pretrained TensorFlow-Keras U-Net checkpoint.
# The community checkpoints for this domain ship as .h5 (256x256 RGB input);
# we resize 512x512 tiles to 256x256 for prediction and back again.
# ---------------------------------------------------------------------------
try:
    import tensorflow as tf  # noqa: F401 - lazy heavy import; required for KerasSegmenter
except ImportError:  # pragma: no cover
    tf = None  # type: ignore


class KerasSegmenter:
    """Loads a pretrained TensorFlow-Keras U-Net and predicts softmax probabilities.

    The checkpoint at ai/models/sources/unet_final_model.h5 expects 256×256 RGB
    input in [0, 1] with self-consistent normalisation (MODEL_MEAN=0.5, MODEL_STD=0.25).
    """

    name = "keras_unet"

    def __init__(self, checkpoint: str | Path, *, n_channels: int = 3, n_classes: int = 5):
        import numpy as np  # noqa: PLC0415

        self.n_channels = n_channels
        self.n_classes = n_classes
        self.checkpoint = Path(checkpoint)

        # Lazy load the Keras model; this keeps the module importable even if TF
        # is not installed (the heuristic fallback still works in that case).
        if tf is None:  # pragma: no cover
            raise ImportError("tensorflow is required for KerasSegmenter")
        self.model = tf.keras.models.load_model(str(self.checkpoint), compile=False)
        logger.info("loaded Keras checkpoint %s (classes=%s)", self.checkpoint, n_classes)

    def predict(self, prepared: np.ndarray) -> tuple[np.ndarray, float]:
        """Predict on a prepared 512x512 float32 [0,1] 3-channel tile.

        Parameters
        ----------
        prepared:
            float32 array (H, W, C) in [0, 1] as produced by ``prepare()``.

        Returns
        -------
        mask : np.ndarray
            (512, 512) uint8 mask (255 = oil, 0 = background).
        confidence : float
            mean softmax probability of the positive (oil) class over the mask.
        """
        # Add batch dimension, resize from 512x512 to 256x256 for the checkpoint.
        batched = tf.expand_dims(
            tf.convert_to_tensor(prepared.astype(np.float32)), axis=0
        )  # (1, 512, 512, 3)
        resized = tf.image.resize(batched, size=(256, 256))  # (1, 256, 256, 3)
        # Predict with the Keras model (5-class softmax).
        proba = self.model(resized, training=False)  # (1, 256, 256, 5)
        # Squeeze batch dim and extract the oil class (index 1) probability map.
        proba = tf.squeeze(proba, axis=0)  # (256, 256, 5)
        oil_prob = proba[:, :, 1]  # (256, 256)
        # Resize the oil-probability map back to 512x512.
        mask_prob = tf.image.resize(
            oil_prob[..., tf.newaxis],
            size=(512, 512),
            method=tf.image.ResizeMethod.BILINEAR,
        )[:, :, 0]  # (512, 512)
        # Binarize at 0.5 and cast to uint8 0-255 using tf.cast.
        mask = tf.cast(tf.greater_equal(mask_prob, 0.5), tf.uint8) * 255
        # Compute confidence as mean positive-class probability over mask pixels.
        mask_float = tf.cast(mask, tf.float32)
        mean_prob = float(tf.reduce_mean(mask_float)) / 255.0  # normalize to 0-1
        # Convert mask to numpy and return.
        mask_np = mask.numpy()
        return mask_np, mean_prob


# ---------------------------------------------------------------------------
# Facade used by the app / scripts
# ---------------------------------------------------------------------------
class Segmenter:
    """Segmentation entry point: pretrained U-Net with heuristic fallback.

        segmenter = Segmenter.load()                      # auto-select
        mask, conf, poly = segmenter.predict(tile, bounds_wgs84)
    ``predict`` never raises on model problems: anything unexpected from the
    model path is caught and replaced by the heuristic (with
    ``prediction.used_fallback = True`` set so the caller can log it).
    """

    def __init__(self, detector: Any, fallback: HeuristicSegmenter | None = None):
        self.detector = detector
        self.fallback = fallback or HeuristicSegmenter()

    @classmethod
    def load(
        cls,
        checkpoint: str | Path | None = None,
        *,
        n_channels: int = 3,
        n_classes: int = 2,
        base: int = 64,
        device: str = "cpu",
        require_checkpoint: bool = False,
    ) -> Segmenter:
        """Build a segmenter, preferring a real checkpoint when it exists.

        ``checkpoint`` defaults to ``AI_MODEL_CHECKPOINT`` or
        ``ai/models/oil_spill_unet.pt``. When ``require_checkpoint=True`` a
        missing checkpoint raises; otherwise the heuristic fallback is used.
        """
        candidates: list[Path] = []
        if checkpoint is not None:
            candidates.append(Path(checkpoint))
        elif os.environ.get("AI_MODEL_CHECKPOINT"):
            candidates.append(Path(os.environ["AI_MODEL_CHECKPOINT"]))
        candidates.append(DEFAULT_CHECKPOINT)

        path = next((p for p in candidates if p.is_file()), None)
        if path is None:
            if require_checkpoint:
                raise FileNotFoundError(
                    "no checkpoint found (searched: "
                    + ", ".join(str(p) for p in candidates) + ")"
                )
            logger.warning(
                "no checkpoint found; using v1 heuristic fallback "
                "(expected for the offline demo)"
            )
            return cls(HeuristicSegmenter())

        # Try Keras (.h5/.keras) first, then PyTorch (.pt).
        ext = path.suffix.lower()
        try:
            if ext in (".h5", ".keras"):
                model = KerasSegmenter(
                    path,
                    n_channels=n_channels,
                    n_classes=n_classes,
                )
                return cls(model)
            model = TorchSegmenter(
                path,
                n_channels=n_channels,
                n_classes=n_classes,
                base=base,
                device=device,
            )
            return cls(model)
        except Exception as exc:  # noqa: BLE001 - never let the model kill the demo
            logger.warning(
                "checkpoint %s failed to load (%s); using heuristic fallback",
                path, exc,
            )
            return cls(HeuristicSegmenter())

    @property
    def uses_fallback(self) -> bool:
        return isinstance(self.detector, HeuristicSegmenter)

    @property
    def model_name(self) -> str:
        return self.detector.name

    def predict(
        self,
        tile: Any,
        bounds_wgs84: tuple[float, float, float, float] | None = None,
        *,
        tile_path: str | Path | None = None,
        scene_id: str = "",
    ) -> SpillPrediction:
        """Segment a single VV tile (or a persisted GeoTIFF path).

        Parameters
        ----------
        tile:
            VV band as float/uint8 ``(H, W)`` (either raw SAR pixels or the
            Task 3.2 [0,1] tile), or a ``(H, W, C)`` already-prepared array.
        bounds_wgs84:
            ``(west, south, east, north)`` of the tile footprint - required for
            polygon georeferencing (from the Task 3.2 fetch contract).
        tile_path:
            Alternative: path to a persisted uint8 GeoTIFF (``ai/models/tiles``).
        scene_id:
            Provenance only, recorded in ``prediction.meta``.

        Returns
        -------
        :class:`SpillPrediction` - always same shape; never raises.
        """
        if tile_path is not None:
            import rasterio

            with rasterio.open(str(tile_path)) as ds:
                band = ds.read(1)  # (H, W) single VV band
            raw01 = raw_vv_band(band)
            prepared = prepare(raw01)
        else:
            arr = np.asarray(tile)
            if arr.ndim == 2:
                raw01 = raw_vv_band(arr)
            else:
                # Already (H, W, C): use the first channel as the VV band.
                raw01 = raw_vv_band(arr)
            prepared = prepare(raw01)

        try:
            if self.uses_fallback:
                mask, confidence = self.detector.predict(raw01)
            else:
                mask, confidence = self.detector.predict(prepared)
            used_fallback = self.uses_fallback
            model_name = self.detector.name
        except Exception as exc:  # noqa: BLE001 - model must never kill the demo
            logger.warning("model predict failed (%s); running heuristic", exc)
            mask, confidence = self.fallback.predict(raw01)
            used_fallback = True
            model_name = self.fallback.name

        polygon = None
        area_m2 = None
        if mask.any() and bounds_wgs84 is not None:
            polygon = mask_to_polygon(mask, bounds_wgs84)
            if polygon is not None:
                lat_ref = float(bounds_wgs84[1])  # south edge reference latitude
                area_m2 = polygon_area_m2(polygon, lat_ref)

        return SpillPrediction(
            mask=mask,
            confidence=float(confidence),
            polygon=polygon,
            bounds_wgs84=tuple(bounds_wgs84) if bounds_wgs84 else None,
            used_fallback=used_fallback,
            model_name=model_name,
            area_m2=area_m2,
            meta={
                "scene_id": scene_id,
                "input_size": MODEL_INPUT_SIZE,
                "class_index": OIL_CLASS_INDEX,
            },
        )


def load_segmenter(**kwargs: Any) -> Segmenter:
    """Module-level helper mirroring ``Segmenter.load``."""
    return Segmenter.load(**kwargs)