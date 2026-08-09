"""Probe for the EOSDIS / NASA GIBS daily optical browse imagery integration.

Verifies, end to end, that the freshness fallback source works:
  1) Resolves the GIBS EPSG:4326 tile grid for the Mumbai demo box.
  2) Finds the NEWEST available true-color browse tile over that box (probing
     recent days to respect the ~3 h browse latency).
  3) Fetches one representative tile and checks it is a real JPEG response.

No account / key is required for the default corrected-reflectance layers. An
optional ``GIBS_TOKEN`` (Earthdata Login token) is appended as ``?token=`` when
set in ``.env``.

Usage:
    python scripts/probe_gibs.py                       # seeded Mumbai demo box
    python scripts/probe_gibs.py --when 2024-01-15T05:00:00Z --lat 20 --lon 72
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gis.gibs_client import GIBSTileClient, build_tile_url, tile_for_lonlat  # noqa: E402


def parse_when(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lat", type=float, default=20.0, help="latitude (Mumbai demo box centre)")
    parser.add_argument("--lon", type=float, default=72.0, help="longitude")
    parser.add_argument(
        "--bbox",
        default=None,
        help="west,south,east,north instead of --lat/--lon (overrides them)",
    )
    parser.add_argument("--when", default=None, help="query datetime (default now)")
    parser.add_argument("--zoom", type=int, default=None, help="browse zoom (default from env / 9)")
    args = parser.parse_args(argv)

    client = GIBSTileClient()
    when = parse_when(args.when) or datetime.now(timezone.utc)

    if args.bbox:
        try:
            west, south, east, north = (float(x) for x in args.bbox.split(","))
        except ValueError:
            print("[probe_gibs] ERROR: --bbox must be 'west,south,east,north'")
            return 2
    else:
        west, south, east, north = args.lon - 4.0, args.lat - 3.0, args.lon + 4.0, args.lat + 3.0
    bbox = (west, south, east, north)
    zoom = args.zoom or client.settings.zoom
    lon, lat = (west + east) / 2.0, (south + north) / 2.0

    print(f"[probe_gibs] GIBS base            : {client.settings.base}")
    print(f"[probe_gibs] bbox (w,s,e,n)       : {bbox}")
    print(f"[probe_gibs] center               : ({lat:.4f}, {lon:.4f})")
    print(f"[probe_gibs] zoom                 : {zoom}")
    print(f"[probe_gibs] preferred layers     : {client.settings.layers}")
    print(f"[probe_gibs] query time           : {when.isoformat()}")

    col, row = tile_for_lonlat(lon, lat, zoom)
    print(f"\n[probe_gibs] center tile (col,row)  : ({col}, {row})")
    print(f"[probe_gibs] sample tile URL       : "
          f"{build_tile_url(client.settings.base, client.settings.layers[0], when.date(), col, row, zoom)}")

    print("\n[probe_gibs] finding newest available browse tile...")
    found = client.latest_available(lon, lat, when=when, zoom=zoom)
    if not found:
        print("[probe_gibs] ERROR: no GIBS browse tile available in the recent lookback window")
        return 2
    print(f"[probe_gibs] newest available      : layer={found['layer']} date={found['date']}")

    print("\n[probe_gibs] fetching representative tile...")
    try:
        tile = client.fetch_tile(found["layer"], found["date"], col, row, zoom)
    except Exception as exc:  # noqa: BLE001
        print(f"[probe_gibs] ERROR: tile fetch failed: {exc}")
        return 2
    print(f"[probe_gibs] tile url             : {tile['url']}")
    print(f"[probe_gibs] HTTP status           : {tile['status']}")
    print(f"[probe_gibs] content-type          : {tile['content_type']}")
    print(f"[probe_gibs] size                  : {tile['bytes']} bytes")
    is_jpeg = (tile["content_type"] or "").split(";")[0].strip() == "image/jpeg"
    print(f"[probe_gibs] looks like JPEG       : {is_jpeg}")

    print("\n[probe_gibs] region tile set:")
    from gis.gibs_client import tiles_for_bbox

    region = tiles_for_bbox(bbox, zoom)
    print(f"  tile count : {len(region)}")
    print(f"  sample url : {build_tile_url(client.settings.base, found['layer'], found['date'], *region[0], zoom)}")

    if not is_jpeg:
        print("[probe_gibs] ERROR: expected an image/jpeg tile")
        return 2
    print("\n[probe_gibs] SUCCESS - GIBS daily optical browse fallback verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())