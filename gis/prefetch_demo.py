"""Background pre-download job: cache 3-5 SENTINEL-1 GRD scenes for the demo.

Design rule (demo): never let a live demo wait on a slow download. This job
pre-caches a handful of GRD scenes covering the Mumbai demo box into
``gis/scenes/``. Run it once ahead of the demo (task: "by Day 2-3"):

    python -m gis.prefetch_demo --scenes 4

What gets cached per scene (fast, no auth problems):
  * ``scene.json``   - id, title, acquisition time, GeoJSON footprint,
                       S3 URIs, authenticated HTTP download URIs, sizes.
  * ``preview.png``  - official CDSE public thumbnail (small, ~100 KB).

If CDSE S3 dashboard keys are present (``CDSE_S3_ACCESS_KEY`` /
``CDSE_S3_SECRET_KEY``) the full-resolution VV amplitude TIFF is also
downloaded to ``<scene>/measurement/`` so the demo can render pixels offline.

When S3 keys are *not* configured, the job still leaves a fully-searchable
local cache (footprints + previews) and logs how to enable full-resolution.
Full-resolution on-demand reads are documented in ``gis/README.md``
(``S1Scene.open_rasterio`` -> rasterio s3://).
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

from gis.sentinel_client import (
    S1Scene,
    SentinelClient,
    load_cache_index,
    save_cache_index,
    scenes_dir,
)

logger = logging.getLogger("gis.prefetch_demo")


# ---------------------------------------------------------------------------
# Download helpers
# ---------------------------------------------------------------------------
def download_thumbnail(scene: S1Scene, scene_folder: Path, http: httpx.Client) -> Path | None:
    """Fetch the official CDSE thumbnail (public, no auth)."""
    url = scene.thumbnail_url
    if not url:
        return None
    try:
        response = http.get(url, follow_redirects=True, timeout=120)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning("thumbnail failed for %s: %s", scene.id, exc)
        return None
    path = scene_folder / "preview.png"
    path.write_bytes(response.content)
    return path


def download_measurement_tiffs(
    scene: S1Scene,
    scene_folder: Path,
    *,
    polars: tuple[str, ...] = ("vv",),
) -> list[Path]:
    """Download full-resolution amplitude TIFFs from CDSE S3 (needs S3 keys).

    Uses threaded boto3 transfers (much faster than a single-stream download)
    and resumes safely: an existing file is reused only when its size matches
    the size announced by the STAC item; partial files are re-fetched.
    """
    if not (os.getenv("CDSE_S3_ACCESS_KEY") and os.getenv("CDSE_S3_SECRET_KEY")):
        raise RuntimeError("CDSE_S3_ACCESS_KEY / CDSE_S3_SECRET_KEY not configured")

    try:
        import boto3
        from boto3.s3.transfer import TransferConfig
        from botocore.config import Config
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("pip install boto3 to download measurement TIFFs") from exc

    client = boto3.client(
        "s3",
        endpoint_url=os.getenv("CDSE_S3_ENDPOINT", "https://eodata.dataspace.copernicus.eu"),
        aws_access_key_id=os.getenv("CDSE_S3_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("CDSE_S3_SECRET_KEY"),
        region_name=os.getenv("CDSE_S3_REGION", "eu-central-1"),
        config=Config(
            signature_version="s3v4",
            connect_timeout=30,
            read_timeout=120,
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )
    transfer = TransferConfig(
        use_threads=True,
        max_concurrency=8,
        multipart_chunksize=8 * 1024 * 1024,
        multipart_threshold=64 * 1024 * 1024,
    )
    done: list[Path] = []
    for pol, asset in scene.data_asset_map().items():
        if pol.lower() not in polars:
            continue
        s3_uri = asset.get("s3_uri")
        if not s3_uri:
            continue
        bucket, key = _split_s3_uri(s3_uri)
        expected = asset.get("size")
        local = scene_folder / "measurement" / Path(key.rsplit("/", 1)[-1])
        local.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(1, 4):
            if local.exists():
                if _file_complete(local, expected) and raster_opens(local):
                    logger.info("already cached: %s", local.name)
                    done.append(local)
                    break
                logger.info(
                    "invalid/partial file %s (attempt %d/3), re-downloading",
                    local.name,
                    attempt,
                )
                local.unlink(missing_ok=True)
            logger.info("downloading %s (%s MB)...",
                        s3_uri, expected // 1_000_000 if expected else "?")
            try:
                client.download_file(bucket, key, str(local), Config=transfer)
            except Exception as exc:  # noqa: BLE001 - keep going on partial failure
                logger.warning("download failed for %s: %s", s3_uri, exc)
                local.unlink(missing_ok=True)
                break
            if not raster_opens(local):
                logger.warning("download invalid for %s, retrying", s3_uri)
                local.unlink(missing_ok=True)
                continue
            done.append(local)
            break
    return done


def _split_s3_uri(uri: str) -> tuple[str, str]:
    rest = uri.removeprefix("s3://")
    bucket, _, key = rest.partition("/")
    return bucket, key


def _file_complete(path: Path, expected: int | None) -> bool:
    if not path.exists():
        return False
    size = path.stat().st_size
    if size <= 0:
        return False
    if expected:
        return size == expected
    return True


def raster_opens(path: Path) -> bool:
    """Smoke-test a TIFF with rasterio (open + tiny overview read).

    Size alone does not prove a file is usable - an interrupted transfer can
    leave a full-size file with garbage bytes. Returning True only when
    rasterio can actually read pixels avoids caching corrupt rasters.
    """
    try:
        import rasterio
    except ImportError:
        return True
    try:
        with rasterio.open(str(path)) as ds:
            ds.read(1, out_shape=(2, 2))
        return True
    except Exception:  # noqa: BLE001 - any rasterio failure means invalid
        return False


# ---------------------------------------------------------------------------
# Main job
# ---------------------------------------------------------------------------
def pick_demo_scenes(
    client: SentinelClient,
    *,
    lat: float,
    lon: float,
    scenes: int = 4,
    days: int = 120,
    interval_days: int = 7,
) -> list[S1Scene]:
    """Pick up to ``scenes`` distinct nearest GRD scenes across ``days``."""
    now = datetime.now(timezone.utc)
    candidates: dict[str, S1Scene] = {}
    cursor = now
    attempts = 0
    while len(candidates) < scenes and attempts < 60 and cursor > now - timedelta(days=days):
        attempts += 1
        scene = client.search_scene(lat=lat, lon=lon, when=cursor)
        if scene:
            candidates[scene.id] = scene
            logger.info("picked %s (%s)", scene.id[:40], scene.acquisition_time.date())
        cursor -= timedelta(days=interval_days)
    if not candidates:
        raise RuntimeError("no SENTINEL-1 GRD scenes found - check credentials/box")
    ordered = sorted(candidates.values(), key=lambda s: s.acquisition_time, reverse=True)
    return ordered[:scenes]


def cache_scene(scene: S1Scene, *, target_dir: Path, http: httpx.Client) -> Path:
    """Persist one scene (metadata + preview + optional full-res) into the cache."""
    folder = target_dir / scene.id
    folder.mkdir(parents=True, exist_ok=True)

    meta = scene.to_dict()
    meta["footprint"] = scene.footprint
    meta["s3_measurement_uris"] = scene.s3_measurement_uris()
    meta["http_download_uris"] = scene.http_download_uris()
    meta["data_asset_sizes"] = scene.data_asset_sizes()
    meta["cached_at"] = datetime.now(timezone.utc).isoformat()
    meta_path = folder / "scene.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    local_files: list[str] = [meta_path.name]
    thumb = download_thumbnail(scene, folder, http)
    if thumb:
        local_files.append(thumb.name)

    if os.getenv("CDSE_S3_ACCESS_KEY") and os.getenv("CDSE_S3_SECRET_KEY"):
        try:
            tiffs = download_measurement_tiffs(scene, folder)
            local_files.extend(f"measurement/{p.name}" for p in tiffs)
        except Exception as exc:  # noqa: BLE001
            logger.warning("full-resolution download skipped: %s", exc)

    index = load_cache_index(target_dir)
    index[scene.id] = {
        "title": scene.title,
        "acquisition_time": scene.acquisition_time.isoformat(),
        "footprint": scene.footprint,
        "files": local_files,
    }
    save_cache_index(index, target_dir)
    logger.info("cached %s -> %s", scene.id[:40], folder)
    return folder


def prefetch_demo_scenes(
    *,
    lat: float,
    lon: float,
    scenes: int = 4,
    days: int = 120,
    interval_days: int = 7,
    target_dir: Path | None = None,
) -> dict[str, Any]:
    target_dir = target_dir or scenes_dir()
    with SentinelClient() as client:
        picked = pick_demo_scenes(client, lat=lat, lon=lon, scenes=scenes,
                                  days=days, interval_days=interval_days)
        results = {}
        for scene in picked:
            folder = cache_scene(scene, target_dir=target_dir, http=client.http)
            results[scene.id] = str(folder)
    return results


def _demo_center() -> tuple[float, float]:
    bbox = os.getenv("AIS_BBOX", "17,68,23,76").split(",")
    if len(bbox) == 4:
        south, west, north, east = (float(x) for x in bbox)
        return (south + north) / 2, (west + east) / 2
    return 20.0, 72.0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lat", type=float, help="query latitude (default: Mumbai demo box centre)")
    parser.add_argument("--lon", type=float, help="query longitude (default: Mumbai demo box centre)")
    parser.add_argument("--scenes", type=int, default=4, help="number of scenes to cache (3-5)")
    parser.add_argument("--days", type=int, default=120, help="look-back window for picking scenes")
    parser.add_argument("--interval-days", type=int, default=7,
                        help="step between candidate acquisition times")
    parser.add_argument("--target-dir", type=Path, help="cache directory (default: gis/scenes)")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    lat = args.lat if args.lat is not None else _demo_center()[0]
    lon = args.lon if args.lon is not None else _demo_center()[1]

    results = prefetch_demo_scenes(lat=lat, lon=lon, scenes=args.scenes, days=args.days,
                                   interval_days=args.interval_days, target_dir=args.target_dir)
    print(f"\ncached {len(results)} scenes under {(args.target_dir or scenes_dir()).resolve()}:")
    for scene_id, folder in results.items():
        print(f"  - {scene_id}  -> {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
