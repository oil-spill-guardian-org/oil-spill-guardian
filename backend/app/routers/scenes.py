"""Local Sentinel-1 scene catalog API (reads ``gis/scenes/`` on disk).

Serves everything the pre-download job produced so the frontend can browse
the cache with zero network: a scene list with footprints + thumbnails,
per-scene metadata, and pixel statistics proved by a real rasterio read.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from ..core.security import require_operator

REPO_ROOT = Path(__file__).resolve().parents[3]
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]+$")

router = APIRouter(
    prefix="/api/scenes",
    tags=["scenes"],
    dependencies=[Depends(require_operator)],
)


def _cache_paths() -> tuple[Any, Path]:
    """Return (load_cache_index, scenes_dir) wired to the repo's gis module."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from gis.sentinel_client import load_cache_index, scenes_dir

    return load_cache_index, scenes_dir()


def _load_index() -> tuple[dict[str, Any], Path]:
    load_cache_index, scenes = _cache_paths()
    return load_cache_index(scenes), scenes


def _scene_folder(scene_id: str, scenes: Path) -> Path:
    if not _SAFE_ID.fullmatch(scene_id):
        raise HTTPException(status_code=404, detail="unknown scene")
    folder = (scenes / scene_id).resolve()
    if not folder.is_relative_to(scenes) or not folder.is_dir():
        raise HTTPException(status_code=404, detail="scene not cached")
    return folder


def _measurement_summary(folder: Path) -> dict[str, Any] | None:
    meas = folder / "measurement"
    if not meas.is_dir():
        return None
    tiffs = sorted(meas.glob("*.tiff"))
    if not tiffs:
        return None
    path = tiffs[0]
    try:
        import numpy as np
        import rasterio
        from rasterio.windows import Window
    except ImportError:
        return None
    try:
        with rasterio.open(str(path)) as ds:
            h, w = ds.height, ds.width
            win = Window(int(w * 0.5), int(h * 0.5), min(512, w), min(512, h))
            arr = ds.read(1, window=win).astype(float)
        finite = int(np.isfinite(arr).sum())
        return {
            "file": path.name,
            "width": w,
            "height": h,
            "size_mb": round(path.stat().st_size / 1e6, 1),
            "center_window_mean": round(float(np.nanmean(arr)), 2),
            "finite_pct": round(100.0 * finite / arr.size, 2) if arr.size else 0.0,
        }
    except Exception:  # noqa: BLE001 - a corrupt raster must not kill the API
        return None


# -- sub-resources first so they win over /{scene_id} ------------------------
@router.get("/{scene_id}/preview.png")
async def scene_preview(scene_id: str) -> FileResponse:
    _, scenes = _load_index()
    folder = _scene_folder(scene_id, scenes)
    preview = folder / "preview.png"
    if not preview.is_file():
        raise HTTPException(status_code=404, detail="preview not cached")
    return FileResponse(preview, media_type="image/png")


@router.get("/{scene_id}/footprint")
async def scene_footprint(scene_id: str) -> dict[str, Any]:
    index, _ = _load_index()
    if scene_id not in index:
        raise HTTPException(status_code=404, detail="scene not cached")
    footprint = index[scene_id].get("footprint")
    if not footprint:
        raise HTTPException(status_code=404, detail="no footprint for scene")
    return footprint


@router.get("/{scene_id}/stats")
async def scene_stats(scene_id: str) -> dict[str, Any]:
    index, scenes = _load_index()
    if scene_id not in index:
        raise HTTPException(status_code=404, detail="scene not cached")
    summary = _measurement_summary(_scene_folder(scene_id, scenes))
    if summary is None:
        raise HTTPException(status_code=404, detail="no cached measurement for scene")
    return summary


@router.get("/{scene_id}")
async def scene_detail(scene_id: str) -> dict[str, Any]:
    index, _ = _load_index()
    if scene_id not in index:
        raise HTTPException(status_code=404, detail="scene not cached")
    return index[scene_id]


# ---------------------------------------------------------------------------
@router.get("")
async def list_scenes() -> dict[str, Any]:
    index, scenes = _load_index()
    entries: list[dict[str, Any]] = []
    for scene_id in sorted(index):
        meta = index[scene_id]
        folder = scenes / scene_id
        summary = _measurement_summary(folder) if folder.is_dir() else None
        entries.append({
            "id": scene_id,
            "title": meta.get("title", scene_id),
            "acquisition_time": meta.get("acquisition_time"),
            "footprint": meta.get("footprint"),
            "files": meta.get("files", []),
            "has_measurement": summary is not None,
            "summary": summary,
        })
    return {"count": len(entries), "scenes": entries}