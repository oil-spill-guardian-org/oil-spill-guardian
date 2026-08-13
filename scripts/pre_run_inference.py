"""Pre-run segmentation inference on the demo scenes and cache the results
as ``spill_detections`` rows (Task 3.3 acceptance: "demo scenes pre-run +
cached in DB").

For each scenario (A/B/C from ``scripts/data/scenarios/*.meta.json``) it:

1. Loads the scene tile for the scenario point:
   * a persisted Task 3.2 tile in ``ai/models/tiles/{scene}_{lat}_{lon}.tif`` if
     present, or
   * a deterministic *synthetic* demo tile (seeded realistic slick + look-alike
     dark patches) written to ``ai/models/tiles/`` and clearly tagged synthetic.
2. Runs ``Segmenter.load().predict(...)`` (pretrained U-Net when a checkpoint
   exists, otherwise the v1 heuristic fallback - the "demo never dies" path).
3. Ensures a ``sar_scenes`` row and inserts the detected slick polygon as a
   ``spill_detections`` row (geometry POLYGON SRID 4326, confidence, area_m2).
4. Writes the mask PNG to ``ai/models/masks/`` for the demo overlay.

The DB write is best-effort: when PostgreSQL is not reachable the script prints
every prediction (and optionally writes a JSON cache) so the demo still works.

Usage:
    python scripts/pre_run_inference.py [--scenario all] [--skip-db] [--out cache.json]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SCENARIOS_DIR = REPO_ROOT / "scripts" / "data" / "scenarios"
SCENARIO_LETTERS = ("A", "B", "C")
TILES_DIR = REPO_ROOT / "ai" / "models" / "tiles"
MASKS_DIR = REPO_ROOT / "ai" / "models" / "masks"
TILE_SIZE = 512

# Synthetic tile ground footprint (degrees), matching the ~10 m/px GRD tile
# used by gis/raster_utils.crop_tile (512 px * 10 m ~= 5.1 km half-width ~ 0.046 deg).
SYNTHETIC_HALF_DEG = 0.05


def _load_scenario_meta(letter: str) -> dict:
    path = SCENARIOS_DIR / f"{letter}.meta.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def _scenario_payloads(letter: str) -> list[tuple[str, str, float, float]]:
    """Return [(letter, scene_id, lat, lon)] for scenario(s) (case-insensitive)."""
    letter = letter.lower()
    letters: tuple[str, ...] = SCENARIO_LETTERS if letter == "all" else (letter.upper(),)
    out: list[tuple[str, str, float, float]] = []
    for l in letters:
        meta = _load_scenario_meta(l)
        if not meta:
            print(f"[pre_run_inference] scenario {l}: no meta; skipping")
            continue
        out.append((l, str(meta.get("scene") or f"scenario_{l.lower()}"),
                    float(meta["lat"]), float(meta["lon"])))
    return out


# ---------------------------------------------------------------------------
# Synthetic demo tiles (used until real Task 3.2 tiles exist for the scenes)
# ---------------------------------------------------------------------------
def _slick_tile(seed: int, *, rng: np.random.Generator) -> np.ndarray:
    """Deterministic [0,1] tile with an oil slick + a couple of look-alikes.

    The slick is a curved dark ellipse of low backscatter; the look-alikes are
    a smaller dark patch (algae/wake) so the demo honestly exercises the
    'look-alike' failure mode the model card documents.
    """
    size = TILE_SIZE
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    ocean = 0.62 + 0.10 * np.sin(y / 21.0 + seed) * np.cos(x / 29.0)

    # Main slick: rotated ellipse.
    cx, cy = size * 0.55, size * 0.45
    theta = 0.5
    xt = (x - cx) * np.cos(theta) + (y - cy) * np.sin(theta)
    yt = -(x - cx) * np.sin(theta) + (y - cy) * np.cos(theta)
    slick = np.clip(1.0 - (xt / (0.16 * size)) ** 2 - (yt / (0.07 * size)) ** 2,
                    0.0, 1.0)
    # A tail making it resolve like a SAR streak, not a blob.
    tail = np.clip(1.0 - (xt / (0.30 * size)) ** 2 - (yt / (0.04 * size)) ** 4,
                   0.0, 1.0)

    # Look-alike dark patch (out of the correspondence zone).
    lx, ly = size * 0.20, size * 0.25
    lookalike = np.clip(
        1.0 - ((x - lx) / (0.05 * size)) ** 2 - ((y - ly) / (0.05 * size)) ** 2,
        0.0, 1.0,
    )

    img = ocean * (1.0 - 0.85 * np.maximum(slick, tail)) * (1.0 - 0.30 * lookalike)
    img = np.clip(img + rng.normal(0, 0.012, img.shape), 0.0, 1.0)
    return img.astype(np.float32)


def _tile_bounds(lat: float, lon: float) -> tuple[float, float, float, float]:
    return (
        lon - SYNTHETIC_HALF_DEG,
        lat - SYNTHETIC_HALF_DEG,
        lon + SYNTHETIC_HALF_DEG,
        lat + SYNTHETIC_HALF_DEG,
    )


def _find_or_build_tile(
    letter: str, scene_id: str, lat: float, lon: float
) -> tuple[Path, dict]:
    """Locate a real Task 3.2 tile, or generate + persist a synthetic one."""
    TILES_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{scene_id}_{lat:.5f}_{lon:.5f}.tif"
    path = TILES_DIR / name
    if path.exists():
        return path, {"synthetic": False}

    # Deterministic per-scenario seed (stable across restarts).
    seed = 1000 + SCENARIO_LETTERS.index(letter.upper()) * 1013
    rng = np.random.default_rng(seed)
    tile = _slick_tile(seed=seed, rng=rng)
    import rasterio
    from rasterio.transform import from_bounds

    w, s, e, n = _tile_bounds(lat, lon)
    profile = {
        "driver": "GTiff",
        "height": TILE_SIZE,
        "width": TILE_SIZE,
        "count": 1,
        "dtype": "uint8",
        "crs": "EPSG:4326",
        "transform": from_bounds(w, s, e, n, TILE_SIZE, TILE_SIZE),
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write((tile * 255).astype(np.uint8), 1)
        dst.update_tags(scene_id=scene_id, synthetic_demo="true",
                        bounds_wgs84=f"{w},{s},{e},{n}")
    return path, {"synthetic": True}


# ---------------------------------------------------------------------------
# Prediction
# ---------------------------------------------------------------------------
def predict_for_scene(
    letter: str, scene_id: str, lat: float, lon: float
) -> dict:
    from ai.inference import Segmenter

    tile_path, tile_meta = _find_or_build_tile(letter, scene_id, lat, lon)
    bounds = _tile_bounds(lat, lon)

    segmenter = Segmenter.load(checkpoint="ai/models/sources/unet_final_model.h5")
    pred = segmenter.predict(None, bounds, tile_path=tile_path, scene_id=scene_id)

    MASKS_DIR.mkdir(parents=True, exist_ok=True)
    mask_path = MASKS_DIR / f"{scene_id}.png"
    import cv2

    cv2.imwrite(str(mask_path), pred.mask)

    row = {
        "letter": letter,
        "scene_id": scene_id,
        "lat": lat,
        "lon": lon,
        "bounds_wgs84": list(bounds),
        "tile_path": str(tile_path),
        "tile_synthetic": tile_meta["synthetic"],
        "mask_path": str(mask_path),
        "model": pred.model_name,
        "used_fallback": pred.used_fallback,
        "confidence": pred.confidence,
        "area_m2": pred.area_m2,
        "has_slick": pred.has_slick,
        "polygon_wkt": pred.polygon_wkt,
    }
    print(
        f"[pre_run_inference] {letter}: scene={scene_id} "
        f"model={pred.model_name} fallback={pred.used_fallback} "
        f"slick={pred.has_slick} conf={pred.confidence:.3f} "
        f"area={pred.area_m2:.0f}m2 "
        f"({tile_path.name}, synthetic={tile_meta['synthetic']})"
    )
    return row


# ---------------------------------------------------------------------------
# DB caching (mirrors scripts/prepare_offline_demo.py)
# ---------------------------------------------------------------------------
async def _cache_rows(rows: list[dict]) -> None:
    from app.db.base import Base
    from app.db.models import SarScene, SpillDetection
    from app.db.session import SessionLocal, engine
    from geoalchemy2.elements import WKTElement
    from sqlalchemy import select

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as session:
        for row in rows:
            if not row.get("polygon_wkt") or not row.get("has_slick"):
                print(f"[pre_run_inference] {row['scene_id']}: no polygon to cache")
                continue

            scene = await session.scalar(
                select(SarScene).where(SarScene.scene_id == row["scene_id"])
            )
            if scene is None:
                w, s, e, n = row["bounds_wgs84"]
                footprint_wkt = (
                    f"POLYGON(({w} {s},{e} {s},{e} {n},{w} {n},{w} {s}))"
                )
                scene = SarScene(
                    scene_id=row["scene_id"],
                    platform="S1A",
                    sensor="IW",
                    footprint=WKTElement(footprint_wkt, srid=4326),
                    sensed_at=datetime.now(UTC).replace(tzinfo=None),
                )
                session.add(scene)
                await session.flush()
                print(f"[pre_run_inference] inserted sar_scenes id={scene.id}")
            else:
                print(f"[pre_run_inference] existing sar_scenes id={scene.id}")

            spill = await session.scalar(
                select(SpillDetection).where(
                    SpillDetection.sar_scene_id == scene.id
                )
            )
            if spill is None:
                spill = SpillDetection(
                    sar_scene_id=scene.id,
                    source="sar",
                    geometry=WKTElement(row["polygon_wkt"], srid=4326),
                    confidence=row["confidence"],
                    area_m2=row["area_m2"],
                    status="pending",
                )
                session.add(spill)
                await session.flush()
                print(
                    f"[pre_run_inference] inserted spill_detections id={spill.id} "
                    f"conf={spill.confidence:.3f} area={spill.area_m2:.0f}m2"
                )
            else:
                print(f"[pre_run_inference] existing spill_detections id={spill.id}")
        await session.commit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default="all", help="all | A | B | C")
    parser.add_argument("--skip-db", action="store_true",
                        help="skip the spill_detections DB write (offline)")
    parser.add_argument("--out", default=None,
                        help="also write predictions JSON to this path")
    args = parser.parse_args()

    rows = [
        predict_for_scene(letter, scene_id, lat, lon)
        for letter, scene_id, lat, lon in _scenario_payloads(args.scenario.upper())
    ]

    if args.out:
        Path(args.out).write_text(
            json.dumps(rows, indent=2, default=str), encoding="utf-8"
        )
        print(f"[pre_run_inference] wrote predictions to {args.out}")

    if not args.skip_db:
        try:
            asyncio.run(_cache_rows(rows))
        except Exception as exc:  # noqa: BLE001 - never fail the demo for the DB
            print(f"[pre_run_inference] DB cache skipped: {exc}")
            if "geometry" in str(exc):
                print(
                    "[pre_run_inference] -> PostGIS is missing on this server. "
                    "Start the project DB instead:  docker compose up -d postgres  "
                    "then rerun this script (no --skip-db)."
                )
            else:
                print(
                    "[pre_run_inference] (start postgres + create_tables to cache)"
                )
    else:
        print("[pre_run_inference] --skip-db: predictions printed, not cached")


if __name__ == "__main__":
    main()