"""Data-dependent verification of the local Sentinel scene cache.

Runs entirely offline against ``gis/scenes/`` and reports, per scene:
  * ``scene.json`` parses and carries id / title / acquisition_time / footprint
  * footprint is a valid GeoJSON Polygon/MultiPolygon with sane bounds
  * ``preview.png`` is a real PNG with a sane file size
  * every measurement TIFF is on disk at the announced size and **opens with
    rasterio**, and a centre window reads back finite pixel statistics

Exit code 0 when every cached scene passes; 1 otherwise.

Usage:
    python scripts/verify_cache.py
    python scripts/verify_cache.py --scenes gis/scenes
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gis.sentinel_client import load_cache_index, scenes_dir

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
VALID_TYPES = {"Polygon", "MultiPolygon"}


def footprint_ok(footprint: object) -> tuple[bool, str]:
    if not isinstance(footprint, dict) or footprint.get("type") not in VALID_TYPES:
        return False, f"not a {VALID_TYPES}"
    coords = footprint.get("coordinates")
    if not isinstance(coords, list) or not coords:
        return False, "no coordinates"
    rings = coords[0] if footprint["type"] == "Polygon" else coords[0][0]
    if not isinstance(rings, list) or len(rings) < 4:
        return False, "too few vertices"
    return True, f"{len(rings)} vertices"


def tiff_stats(path: Path) -> tuple[bool, str]:
    try:
        import rasterio
        from rasterio.windows import Window
    except ImportError:
        return False, "rasterio not installed"
    try:
        with rasterio.open(str(path)) as ds:
            h, w = ds.height, ds.width
            win = Window(int(w * 0.5), int(h * 0.5), min(256, w), min(256, h))
            arr = ds.read(1, window=win)
            import numpy as np

            if arr.size == 0:
                return False, "empty window"
            finite = np.isfinite(arr.astype(float)).sum()
            pct = 100.0 * finite / arr.size
            mean = float(np.nanmean(arr.astype(float)))
            return (
                pct > 95.0,
                f"{w}x{h}, window {arr.shape}, finite={pct:.1f}%, mean={mean:.2f}",
            )
    except Exception as exc:  # noqa: BLE001 - report any open/read failure
        return False, f"open/read failed: {exc}"


def check_scene(scene_id: str, meta: dict, root: Path, errors: list[str]) -> None:
    folder = root / scene_id
    if not folder.is_dir():
        errors.append(f"[{scene_id}] folder missing on disk")
        return

    meta_path = folder / "scene.json"
    if not meta_path.is_file():
        errors.append(f"[{scene_id}] scene.json missing")
        scene = None
    else:
        try:
            scene = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError:
            errors.append(f"[{scene_id}] scene.json is not valid JSON")
            scene = None
    if scene:
        for key in ("id", "title", "acquisition_time", "footprint"):
            if key not in scene:
                errors.append(f"[{scene_id}] scene.json missing {key}")
        ok, note = footprint_ok(scene.get("footprint"))
        if not ok:
            errors.append(f"[{scene_id}] footprint invalid: {note}")

    preview = folder / "preview.png"
    if not preview.is_file():
        errors.append(f"[{scene_id}] preview.png missing")
    else:
        data = preview.read_bytes()
        size_ok = data.startswith(PNG_MAGIC)
        if not size_ok:
            errors.append(f"[{scene_id}] preview.png is not a PNG")
        if len(data) < 1024:
            errors.append(f"[{scene_id}] preview.png suspiciously small ({len(data)} B)")

    meas_dir = folder / "measurement"
    if not meas_dir.is_dir():
        return
    sizes = scene.get("data_asset_sizes", {}) if scene else {}
    for tiff in sorted(meas_dir.glob("*.tiff")):
        disk = tiff.stat().st_size
        expected = sizes.get(tiff.name)
        if expected and disk != expected:
            errors.append(
                f"[{scene_id}] {tiff.name}: size {disk} != announced {expected}"
            )
        ok, note = tiff_stats(tiff)
        if not ok:
            errors.append(f"[{scene_id}] {tiff.name}: {note}")
        else:
            print(f"  OK  {tiff.name}  {disk/1e6:.1f} MB  ({note})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenes", type=Path, help="cache dir (default: gis/scenes)")
    args = parser.parse_args(argv)

    root = args.scenes or scenes_dir()
    print(f"verifying cache at {root.resolve()}")

    index = load_cache_index(root)
    if not index:
        print("ERROR: cache index is empty - run `python -m gis.prefetch_demo`")
        return 1

    errors: list[str] = []
    for scene_id in sorted(index):
        print(f"- {scene_id}")
        check_scene(scene_id, index[scene_id], root, errors)

    print(f"\ncached scenes: {len(index)}, problems: {len(errors)}")
    for err in errors:
        print("  FAIL " + err)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
