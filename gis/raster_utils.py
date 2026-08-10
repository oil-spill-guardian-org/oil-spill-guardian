"""SAR raster preprocessing utilities (Task 3.2).

Converts a raw SENTINEL-1 GRD measurement into a clean, model-ready
512x512 uint8 tile centred on an anomaly point, plus the tile's WGS84
bounds so the segmentation model / map overlay can georeference results.

Pipeline (in order)
--------------------
1. Read the VV amplitude band (rasterio).
2. Sigma-nought calibration when the source provides calibration params,
   otherwise plain min-max normalisation.
3. Lee speckle filter (scipy.ndimage, 3x3).
4. Crop a 512x512 tile centred on the anomaly point (bbox is first
   reprojected from WGS84 into the scene CRS).
5. Clip to the [0.5 %, 99.5 %] percentiles, normalise to [0, 1].
6. Return ``PreprocessedTile`` with both the float array (0..1) and the
   crop's WGS84 bounds (west, south, east, north) - critical for polygon
   georeferencing on the Leaflet map.
7. Persist an uint8 GeoTIFF to ``ai/models/tiles/`` when requested.

Dependencies: rasterio, numpy, scipy. ``geopandas`` / ``pyproj`` are used
lazily for CRS reprojection when available (rasterio ships ``rasterio.warp``
which is used as the primary reprojection path).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

logger = logging.getLogger("gis.raster_utils")

# Default tile side in pixels (the segmentation model's fixed input size).
TILE_SIZE = 512

# Output root for persisted tiles.
DEFAULT_TILES_DIR = Path("ai/models/tiles")

# Resolution (metres per pixel, azimuth x range) used when re-sampling a
# GRD measurement to a target pixel size during the tile crop. Sentinel-1
# GRDH IW is nominally 10 m.
GRD_METERS_PER_PIXEL = 10.0


# ---------------------------------------------------------------------------
# Small value objects
# ---------------------------------------------------------------------------
@dataclass
class PreprocessedTile:
    """A cleaned, model-ready SAR tile and its georeferencing context.

    Attributes
    ----------
    array:
        Normalised float32 array in [0, 1] with shape (512, 512).
    bounds_wgs84:
        ``(west, south, east, north)`` of the tile footprint in WGS84.
    crs:
        The source scene CRS (e.g. ``EPSG:32643``). Kept for provenance.
    scene_id:
        Provider scene identifier used for the output filename.
    calibration:
        ``"sigma0"`` or ``"minmax"`` depending on which path was applied.
    meta:
        Source raster metadata (profile) as returned by rasterio.
    """

    array: np.ndarray
    bounds_wgs84: tuple[float, float, float, float]
    crs: Any = None
    scene_id: str = ""
    calibration: str = "minmax"
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def shape(self) -> tuple[int, int]:
        return self.array.shape

    @property
    def dtype(self) -> np.dtype:
        return self.array.dtype


# ---------------------------------------------------------------------------
# Calibration helpers
# ---------------------------------------------------------------------------
def _find_asset_band(path: str | Path) -> int:
    """Return the 1-based band index for VV when a TIFF has multiple bands.

    Sentinel-1 measurement TIFFs are typically single-band; multi-band
    COGs occasionally stack VV/VH. We default to band 1 (VV) which is the
    amplitude band the pipeline is designed for.
    """
    return 1


def _sigma0_lut(band: np.ndarray, tags: dict[str, Any]) -> np.ndarray:
    """Apply sigma-nought calibration from raster tags.

    The calibration LUTs are normally stored alongside the SAFE product in
    ``calibration/calibration-s1a-iw-grd-vv-*.tiff``. When the tags are not
    present (e.g. direct CDSE COG read), we degrade gracefully to min-max
    normalisation - matching the task's "if params available" requirement.
    """
    if tags is None or not tags:
        raise ValueError("sigma0 calibration tags not available")

    # Two common encodings:
    #   1. "sigmaNought" / "noiseRange" / "noiseAzimuth" keys
    #   2. "calibration_lut" arrays embedded as string blobs
    if "sigmaNought" in tags:
        gamma = np.asarray(tags["sigmaNought"], dtype=np.float64)
    elif "sigma0_lut" in tags:
        gamma = np.asarray(tags["sigma0_lut"], dtype=np.float64)
    else:
        raise ValueError("sigma0 calibration tags not available")

    beta = _db_to_linear(gamma)
    if beta.shape == band.shape:
        calibrated = band.astype(np.float64) / (beta + 1e-10)
    else:
        # LUT is a lookup table over the image; interpolate to band size.
        cal = np.interp(
            np.linspace(0, 1, band.size),
            np.linspace(0, 1, beta.size),
            beta.ravel(),
        ).reshape(band.shape)
        calibrated = band.astype(np.float64) / (cal + 1e-10)
    return calibrated


def _db_to_linear(values: Any) -> np.ndarray:
    """Convert a dB lookup table to linear power."""
    arr = np.asarray(values, dtype=np.float64)
    return np.power(10.0, arr / 10.0)


# ---------------------------------------------------------------------------
# Lee speckle filter
# ---------------------------------------------------------------------------
def apply_lee_filter(
    image: np.ndarray,
    window_size: int = 3,
    noise_var_ratio: float = 0.25,
) -> np.ndarray:
    """Apply a Lee speckle filter using local mean/variance (scipy.ndimage).

    The classical Lee filter assumes multiplicative speckle::

        I = R * n

    and produces the minimum-mean-square-error estimate::

        R_hat = mean + k * (I - mean)
        k     = var / (mean^2 * noise_var + var)

    with ``noise_var_ratio`` approximating the ratio of the noise variance
    to the mean. For 3x3 windows this is a cheap, effective despeckler that
    preserves edges.

    Parameters
    ----------
    image:
        2D array to filter (assumed non-negative, floating point).
    window_size:
        Side length of the (square) local statistics window (must be odd).
    noise_var_ratio:
        Tuning constant for the noise variance; smaller values smooth less,
        larger values smooth more.

    Returns
    -------
    Filtered image with the same shape/dtype as ``image`` (float64).
    """
    from scipy.ndimage import uniform_filter

    if image.ndim != 2:
        raise ValueError("Lee filter expects a 2D array")
    if window_size % 2 == 0:
        raise ValueError("window_size must be odd")

    img = np.asarray(image, dtype=np.float64)

    mean = uniform_filter(img, size=window_size, mode="reflect")
    sqr_mean = uniform_filter(img * img, size=window_size, mode="reflect")
    variance = np.clip(sqr_mean - mean * mean, 0.0, None)

    # k = var / (mean^2 * sigma_n^2 + var), sigma_n^2 ~ noise_var_ratio * mean^2
    denom = mean * mean * noise_var_ratio + variance
    k = np.divide(
        variance,
        denom,
        out=np.zeros_like(variance),
        where=denom > 1e-12,
    )

    filtered = mean + k * (img - mean)

    # For homogeneous windows the filter approaches the local mean, which is
    # the intended behaviour; keep non-negative.
    return np.clip(filtered, 0.0, None)


# ---------------------------------------------------------------------------
# Normalisation helpers
# ---------------------------------------------------------------------------
def clip_percentiles(
    image: np.ndarray,
    low: float = 0.5,
    high: float = 99.5,
) -> np.ndarray:
    """Clip to the ``[low, high]`` percentiles (default [0.5 %, 99.5 %])."""
    img = np.asarray(image, dtype=np.float64)
    if img.size == 0:
        return img
    lo, hi = np.percentile(img, [low, high])
    if np.isclose(hi - lo, 0.0):
        hi = lo + 1.0
    return np.clip(img, lo, hi)


def normalise_01(image: np.ndarray) -> np.ndarray:
    """Normalise an array to ``[0, 1]``."""
    img = np.asarray(image, dtype=np.float64)
    mn, mx = np.nanmin(img), np.nanmax(img)
    if np.isclose(mx - mn, 0.0):
        return np.full_like(img, 0.0)
    return (img - mn) / (mx - mn)


# ---------------------------------------------------------------------------
# Reprojection helpers
# ---------------------------------------------------------------------------
def _reproject_bounds(
    bounds: tuple[float, float, float, float],
    src_crs: Any,
    dst_crs: Any,
) -> tuple[float, float, float, float]:
    """Reproject ``(west, south, east, north)`` bounds between CRSs.

    Uses ``rasterio.warp.transform_bounds`` when rasterio is available,
    falling back to shapely/pyproj through a lazy import.
    """
    from rasterio.warp import transform_bounds

    west, south, east, north = bounds
    out = transform_bounds(
        src_crs,
        dst_crs,
        west,
        south,
        east,
        north,
        densify_pts=21,
    )
    return (float(out[0]), float(out[1]), float(out[2]), float(out[3]))


# ---------------------------------------------------------------------------
# Tile cropping
# ---------------------------------------------------------------------------
def crop_tile(
    dataset: Any,
    lat: float,
    lon: float,
    size: int = TILE_SIZE,
    meters_per_pixel: float = GRD_METERS_PER_PIXEL,
) -> tuple[np.ndarray, tuple[float, float, float, float], dict[str, Any]]:
    """Read a ``size x size`` window centred on ``(lat, lon)``.

    The WGS84 point is reprojected into the scene CRS, a ``meters_per_pixel``
    grid is built around it, and rasterio's ``reproject`` re-samples the
    source window into a regular north-up grid (useful for georeferencing).

    Parameters
    ----------
    dataset:
        An open rasterio dataset (the VV band).
    lat, lon:
        Anomaly point in WGS84.
    size:
        Output tile side in pixels (default 512).
    meters_per_pixel:
        Target resolution in metres/pixel (default 10 m for GRDH IW).

    Returns
    -------
    ``(array, wgs84_bounds, profile)`` where ``array`` is the resampled
    ``(size, size)`` float64 array, ``wgs84_bounds`` is the footprint in
    ``(west, south, east, north)`` order, and ``profile`` is a copy of the
    dataset's profile updated with the new shape/transform.
    """
    import rasterio
    from rasterio.transform import from_bounds
    from rasterio.warp import reproject
    from rasterio.warp import transform as transform_coords

    src_crs = dataset.crs
    if src_crs is None:
        raise ValueError("dataset has no CRS; cannot geolocate the tile")

    # Reproject the query point into the scene CRS.
    xs, ys = transform_coords("EPSG:4326", src_crs, [lon], [lat])
    x, y = float(xs[0]), float(ys[0])

    half = meters_per_pixel * size / 2.0
    left, bottom, right, top = x - half, y - half, x + half, y + half

    dst_transform = from_bounds(left, bottom, right, top, size, size)
    dst_crs = src_crs

    destination = np.empty((size, size), dtype=np.float64)

    reproject(
        source=rasterio.band(dataset, 1),
        destination=destination,
        src_transform=dataset.transform,
        src_crs=src_crs,
        src_nodata=dataset.nodata,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=rasterio.enums.Resampling.bilinear,
    )

    # Footprint of the output tile in WGS84.
    wgs_bounds = _reproject_bounds(
        (left, bottom, right, top), src_crs, "EPSG:4326"
    )

    profile = dict(dataset.profile)
    profile.update(
        driver="GTiff",
        height=size,
        width=size,
        count=1,
        dtype="float64",
        crs=dst_crs,
        transform=dst_transform,
    )
    return destination, wgs_bounds, profile


def _sanitise_scene_id(scene_id: str) -> str:
    """Make a scene id safe for a filename (keep alnum, '-', '_')."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", scene_id)


# ---------------------------------------------------------------------------
# Persist helper
# ---------------------------------------------------------------------------
def write_tile_uint8(
    tile: PreprocessedTile,
    *,
    output_dir: Path | None = None,
    scene_id: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> Path:
    """Persist the tile as an uint8 GeoTIFF.

    File name follows the task spec::

        ai/models/tiles/{scene_id}_{lat}_{lon}.tif

    (underscores separate the fields; ``*`` is not used because it is an
    illegal filename character on Windows). If ``lat`` / ``lon`` are not
    given, only ``{scene_id}.tif`` is written.

    The array is rescaled from ``[0, 1]`` to ``[0, 255]`` and cast to
    ``uint8`` (the segmentation model's expected input dtype).
    """
    import rasterio

    output_dir = output_dir or DEFAULT_TILES_DIR
    output_dir.mkdir(parents=True, exist_ok=True)

    sid = _sanitise_scene_id(scene_id or tile.scene_id or "scene")
    if lat is not None and lon is not None:
        name = f"{sid}_{lat:.5f}_{lon:.5f}.tif"
    else:
        name = f"{sid}.tif"
    path = output_dir / name

    uint8_img = (np.clip(tile.array, 0.0, 1.0) * 255.0).astype(np.uint8)

    profile = dict(tile.meta or {})
    # Block sizing only makes sense for tiled rasters; drop it so the
    # (default, untiled) output GeoTIFF writes cleanly.
    profile.pop("blockxsize", None)
    profile.pop("blockysize", None)
    profile.update(
        driver="GTiff",
        height=tile.shape[0],
        width=tile.shape[1],
        count=1,
        dtype="uint8",
        crs="EPSG:4326",
    )
    # GeoTIFF transform for WGS84 bounds (north-up).
    west, south, east, north = tile.bounds_wgs84
    profile["transform"] = rasterio.transform.from_bounds(
        west, south, east, north, tile.shape[1], tile.shape[0]
    )

    with rasterio.open(path, "w", **profile) as dst:
        dst.write(uint8_img, 1)
        dst.update_tags(
            scene_id=tile.scene_id,
            calibration=tile.calibration,
            bounds_wgs84=",".join(f"{v:.8f}" for v in tile.bounds_wgs84),
        )

    logger.info("wrote uint8 tile -> %s (512x512)", path)
    return path


# ---------------------------------------------------------------------------
# Main preprocessing entry point
# ---------------------------------------------------------------------------
def preprocess_scene_window(
    dataset: Any,
    *,
    lat: float,
    lon: float,
    scene_id: str = "",
    size: int = TILE_SIZE,
    meters_per_pixel: float = GRD_METERS_PER_PIXEL,
    apply_sigma0: bool = True,
) -> PreprocessedTile:
    """Run the full preprocessing pipeline on an open rasterio dataset.

    Parameters
    ----------
    dataset:
        An open rasterio dataset whose band 1 is VV amplitude.
    lat, lon:
        Anomaly point (WGS84) used to centre the tile.
    scene_id:
        Scene identifier (only used for provenance / output naming).
    size:
        Tile side in pixels.
    meters_per_pixel:
        Target resolution when cropping.
    apply_sigma0:
        When True, attempt sigma-nought calibration from dataset tags;
        falls back to min-max normalisation if the tags are unavailable.

    Returns
    -------
    :class:`PreprocessedTile` with ``array`` in ``[0, 1]`` (float32) and
    ``bounds_wgs84`` set.
    """
    if dataset.count < 1:
        raise ValueError("dataset has no bands")

    # 1. Crop the ``size x size`` window centred on the anomaly *first*. This is
    #    the georeferencing backbone: the returned WGS84 bounds are the exact
    #    footprint of the array the model sees, so the tile and its bounds are
    #    always consistent (and the shape is always ``(size, size)``).
    tile_arr, wgs_bounds, profile = crop_tile(
        dataset,
        lat=lat,
        lon=lon,
        size=size,
        meters_per_pixel=meters_per_pixel,
    )

    # 2. Calibrate (sigma0 when params available, else min-max fallback). The
    #    calibration is pointwise, so applying it to the crop is equivalent to
    #    running it on the whole scene then cropping - but far cheaper.
    calibration = "minmax"
    if apply_sigma0:
        try:
            tile_arr = _sigma0_lut(tile_arr, dict(dataset.tags()))
            tile_arr = np.asarray(tile_arr, dtype=np.float64)
            calibration = "sigma0"
        except (ValueError, KeyError, TypeError):
            logger.debug("sigma0 params unavailable; using min-max normalisation")

    # 3. Lee speckle filter (3x3) on the crop only.
    filtered = apply_lee_filter(tile_arr, window_size=3)

    # 4. Clip to [0.5 %, 99.5 %] then normalise to [0, 1].
    normalised = normalise_01(clip_percentiles(filtered)).astype(np.float32)

    return PreprocessedTile(
        array=normalised,
        bounds_wgs84=wgs_bounds,
        crs=profile.get("crs"),
        scene_id=scene_id,
        calibration=calibration,
        meta=profile,
    )


def preprocess_scene_file(
    path: str | Path,
    *,
    lat: float,
    lon: float,
    scene_id: str = "",
    size: int = TILE_SIZE,
    meters_per_pixel: float = GRD_METERS_PER_PIXEL,
    apply_sigma0: bool = True,
) -> PreprocessedTile:
    """Convenience wrapper that opens a raster path and preprocesses it."""
    import rasterio

    with rasterio.open(str(path)) as dataset:
        return preprocess_scene_window(
            dataset,
            lat=lat,
            lon=lon,
            scene_id=scene_id,
            size=size,
            meters_per_pixel=meters_per_pixel,
            apply_sigma0=apply_sigma0,
        )
