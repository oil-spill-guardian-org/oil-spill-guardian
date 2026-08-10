"""SAR scene fetching + preprocessing service (Task 3.2).

Orchestrates the image preprocessing pipeline for a detected anomaly:

1. Find a cached (or on-demand) SENTINEL-1 GRD scene intersecting the anomaly
   point via :class:`gis.sentinel_client.S1Scene`.
2. Read the VV band, apply sigma-nought calibration (or min-max), Lee speckle
   filter, and crop a 512x512 tile centred on the anomaly (see
   :mod:`gis.raster_utils`).
3. Return both the clean float tile array and the tile's WGS84 bounds, then
   persist an uint8 GeoTIFF to ``ai/models/tiles/{scene_id}_{lat}_{lon}.tif``.

The emitter/consumer contract (consumed by Task 3.3 segmentation and Task 6.3
map overlay) is a dict matching the following shape::

    {
        "scene_id": "S1A_IW_GRDH_1SDV_...",
        "array": [[0.0, 0.1, ...], ...],      # 512x512 float in [0,1]
        "bounds_wgs84": [west, south, east, north],
        "calibration": "sigma0" | "minmax",
        "tile_path": "ai/models/tiles/...tif",
    }
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[2]  # backend/
REPO_ROOT = BACKEND.parent  # repo root (home of the gis/ package)
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from gis.raster_utils import (  # noqa: E402
    TILE_SIZE,
    preprocess_scene_file,
    preprocess_scene_window,
    write_tile_uint8,
)
from gis.sentinel_client import S1Scene, scenes_dir  # noqa: E402

logger = logging.getLogger("app.services.sar_fetcher")

# Default output root for persisted tiles (repo-root/ai/models/tiles).
DEFAULT_TILE_OUTPUT_DIR = REPO_ROOT / "ai" / "models" / "tiles"


# ---------------------------------------------------------------------------
# Scene resolution helpers
# ---------------------------------------------------------------------------
def _find_scene_folder(scene_id: str, cache_root: Path | None = None) -> Path | None:
    """Locate the local cache folder ``<cache_root>/<scene_id>``.

    Returns ``None`` when the scene is not present locally (the caller can
    fall back to an on-demand S3 read).
    """
    root = cache_root or scenes_dir()
    folder = root / scene_id
    return folder if folder.is_dir() else None


def _find_measurement_tiff(scene: S1Scene, cache_root: Path | None = None) -> Path | None:
    """Return the local VV measurement TIFF for ``scene`` (or ``None``)."""
    cached = scene.cached_measurement_paths(
        scenes_dir_path=cache_root, polars=("vv",)
    )
    if cached:
        return cached[0]
    return None


def _resolve_scene(
    lat: float,
    lon: float,
    *,
    scene_id: str | None = None,
    cache_root: Path | None = None,
    when: Any = None,
) -> tuple[S1Scene, Path | None]:
    """Resolve the scene object and its local measurement path.

    Returns ``(scene, local_path)`` where ``local_path`` may be ``None`` when
    no cached TIFF exists (caller then streams from S3).
    """
    if scene_id:
        folder = _find_scene_folder(scene_id, cache_root)
        if folder is not None:
            meta_file = folder / "scene.json"
            if meta_file.exists():
                import json

                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                scene = S1Scene(
                    id=meta.get("id", scene_id),
                    title=meta.get("title", scene_id),
                    acquisition_time=_parse_iso(meta.get("acquisition_time")),
                    footprint=meta.get("footprint", {}),
                    properties={},
                )
            else:
                # Minimal scene object; we only need cached_measurement_paths.
                scene = S1Scene(
                    id=scene_id,
                    title=scene_id,
                    acquisition_time=None,
                    footprint={},
                )
            tiff = _find_measurement_tiff(scene, cache_root)
            return scene, tiff
        # No local cache entry - try the Sentinel client (may hit the network).
        from gis.sentinel_client import SentinelClient

        with SentinelClient() as client:
            scene = client.search_scene(lat=lat, lon=lon, when=when)
            if scene is None:
                raise FileNotFoundError(
                    f"no SENTINEL-1 scene found for ({lat}, {lon})"
                )
            return scene, _find_measurement_tiff(scene, cache_root)

    # No scene id given: use the STAC search to find the nearest scene.
    from gis.sentinel_client import SentinelClient

    with SentinelClient() as client:
        scene = client.search_scene(lat=lat, lon=lon, when=when)
        if scene is None:
            raise FileNotFoundError(
                f"no SENTINEL-1 scene found for ({lat}, {lon})"
            )
        return scene, _find_measurement_tiff(scene, cache_root)


def _parse_iso(value: str | None) -> Any:
    from datetime import datetime, timezone

    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def fetch_and_preprocess(
    lat: float,
    lon: float,
    *,
    scene_id: str | None = None,
    when: Any = None,
    persist: bool = True,
    output_dir: Path | None = None,
    cache_root: Path | None = None,
) -> dict[str, Any]:
    """Fetch a GRD scene for an anomaly and produce a clean 512x512 tile.

    Parameters
    ----------
    lat, lon:
        Anomaly point in WGS84 - the tile centre.
    scene_id:
        Optional provider scene id. When omitted, the nearest GRD scene is
        resolved via STAC.
    when:
        Reference time for scene search (defaults to now).
    persist:
        When True, write the uint8 tile to ``ai/models/tiles``.
    output_dir:
        Override the tile output directory.
    cache_root:
        Override the local scene cache root (defaults to ``gis/scenes``).

    Returns
    -------
    dict with keys:
        ``scene_id``, ``array`` (list of lists, 512x512 float in [0,1]),
        ``bounds_wgs84`` (``[west, south, east, north]``),
        ``calibration``, ``tile_path`` (str, when persisted).
    """
    scene, local_tiff = _resolve_scene(
        lat, lon, scene_id=scene_id, cache_root=cache_root, when=when
    )
    sid = scene.id

    if local_tiff is not None:
        logger.info("preprocessing cached measurement %s", local_tiff)
        tile = preprocess_scene_file(
            local_tiff,
            lat=lat,
            lon=lon,
            scene_id=sid,
            size=TILE_SIZE,
        )
    else:
        # No local file: stream the VV band from S3 via the scene's
        # open_rasterio() context manager (requires CDSE S3 credentials).
        logger.info("streaming scene %s from CDSE S3", sid)
        with scene.open_rasterio() as dataset:
            tile = preprocess_scene_window(
                dataset,
                lat=lat,
                lon=lon,
                scene_id=sid,
                size=TILE_SIZE,
            )

    result: dict[str, Any] = {
        "scene_id": sid,
        "array": tile.array.tolist(),
        "bounds_wgs84": list(tile.bounds_wgs84),
        "calibration": tile.calibration,
        "shape": list(tile.shape),
    }

    if persist:
        path = write_tile_uint8(
            tile,
            output_dir=output_dir or DEFAULT_TILE_OUTPUT_DIR,
            scene_id=sid,
            lat=lat,
            lon=lon,
        )
        result["tile_path"] = str(path)

    return result


def preprocess_cached_scene(
    scene_id: str,
    lat: float,
    lon: float,
    *,
    persist: bool = True,
    output_dir: Path | None = None,
    cache_root: Path | None = None,
) -> dict[str, Any]:
    """Preprocess a locally cached scene by id (no network).

    Convenience wrapper around :func:`fetch_and_preprocess` for the
    acceptance criterion "one cached scene produces a clean tile".
    """
    return fetch_and_preprocess(
        lat,
        lon,
        scene_id=scene_id,
        persist=persist,
        output_dir=output_dir,
        cache_root=cache_root,
    )