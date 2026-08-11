"""Live probe for the SAR preprocessing pipeline (Task 3.2).

Runs the full pipeline against a *cached* Sentinel-1 GRD scene and reports:

  * the preprocessed tile: 512x512 float32 in [0, 1]
  * the tile's WGS84 bounds (west, south, east, north) - the footprint the map
    overlay uses to georeference results
  * the persisted uint8 GeoTIFF path (for the visual coastline check: open it
    in QGIS / a viewer and confirm a coastline or known feature is visible)

Fully offline when `--scene-id` matches a scene already in `gis/scenes/`
(seed it with `python -m gis.prefetch_demo`). Without `--scene-id` it falls
back to a remote CDSE STAC search (needs CDSE credentials).

Usage:
    python scripts/probe_sar.py --scene-id S1A_IW_GRDH_1SDV_... --lat 20.0 --lon 72.0
"""
import argparse
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services.sar_fetcher import (  # noqa: E402
    DEFAULT_TILE_OUTPUT_DIR,
    preprocess_cached_scene,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scene-id", help="cached scene id (offline); else a remote search is tried")
    parser.add_argument("--lat", type=float, required=True, help="anomaly latitude (WGS84)")
    parser.add_argument("--lon", type=float, required=True, help="anomaly longitude (WGS84)")
    parser.add_argument("--no-persist", action="store_true", help="skip writing the uint8 GeoTIFF")
    args = parser.parse_args(argv)

    result = preprocess_cached_scene(
        args.scene_id,
        args.lat,
        args.lon,
        persist=not args.no_persist,
        output_dir=DEFAULT_TILE_OUTPUT_DIR,
    )

    print("[probe_sar] preprocessing result:")
    print(f"  scene_id      : {result['scene_id']}")
    print(f"  shape         : {result['shape']}")
    print(f"  calibration   : {result['calibration']}")
    print(f"  bounds_wgs84  : west={result['bounds_wgs84'][0]:.6f} "
          f"south={result['bounds_wgs84'][1]:.6f} "
          f"east={result['bounds_wgs84'][2]:.6f} "
          f"north={result['bounds_wgs84'][3]:.6f}")
    if result.get("tile_path"):
        print(f"  tile_path     : {result['tile_path']}")
        print("\n  Visual check: open the GeoTIFF above in QGIS (EPSG:4326); a coastline")
        print("  or known feature should be recognisable in the 512x512 tile.")
    else:
        print("\n  (persist disabled - no tile written)")

    return 0


if __name__ == "__main__":
    sys.exit(main())