"""Probe for the Copernicus Data Space Ecosystem (CDSE) Sentinel-1 integration.

Verifies, end to end:
  1) OAuth2 token (client_credentials here; password grant is tried first when
     CDSE_USERNAME/CDSE_PASSWORD are set) + auto-refresh without error.
  2) STAC search for the nearest SENTINEL-1 GRD scene to a seeded coordinate.
  3) The local scene cache under gis/scenes/.

Reads CDSE_CLIENT_ID / CDSE_CLIENT_SECRET (+ optional CDSE_USERNAME/PASSWORD)
from .env. For info only, never committed with keys.

Usage:
    python scripts/probe_sentinel.py                      # seeded Mumbai default
    python scripts/probe_sentinel.py --when 2024-01-15T05:00:00Z --lat 20 --lon 72
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gis import SentinelClient, scenes_dir
from gis.sentinel_client import load_cache_index


def mask(token: str) -> str:
    return token[:18] + "..." if len(token) > 18 else "(short)"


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
    parser.add_argument("--when", default="2024-01-15T05:00:00Z", help="query datetime (seeded)")
    args = parser.parse_args(argv)

    with SentinelClient() as client:
        print("[probe_sentinel] requesting access token (auto-refresh check)...")
        first = client.token
        second = client.token  # served from cache, must not re-auth
        client._token_manager.clear_cache()  # force next call to refresh/obtain
        third = client.token
        print(f"[probe_sentinel] token cached stable  : {first == second}")
        print(f"[probe_sentinel] token refreshed ok   : {bool(third) and third != first}")
        print(f"[probe_sentinel] token len / mask     : {len(first)} / {mask(first)}")

        print(f"\n[probe_sentinel] search_scene(lat={args.lat}, lon={args.lon}, when={args.when})...")
        scene = client.search_scene(lat=args.lat, lon=args.lon, when=parse_when(args.when))
        if not scene:
            print("[probe_sentinel] ERROR: no SENTINEL-1 GRD scene found near the seeded coordinate")
            return 2
        print("[probe_sentinel] GRD scene found:")
        print(f"  id             : {scene.id}")
        print(f"  title          : {scene.title}")
        print(f"  acquisition    : {scene.acquisition_time.isoformat()}")
        print(f"  GRDH/IW/COG    : {scene.is_grdh}/{scene.is_iw}/{scene.is_cog}")
        print(f"  footprint (GeoJSON) : {json.dumps(scene.footprint)[:120]}...")
        print(f"  s3_root        : {scene.s3_root}")

    print(f"\n[probe_sentinel] local scene cache ({scenes_dir()}):")
    index = load_cache_index(scenes_dir())
    for scene_id, meta in sorted(index.items(), key=lambda kv: kv[1].get("acquisition_time", "")):
        print(f"  - {scene_id}")
    print(f"  cache entries  : {len(index)}")

    return 0


if __name__ == "__main__":
    sys.exit(main())