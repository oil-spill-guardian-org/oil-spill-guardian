"""Probe for Kpler / DataDocked AIS APIs with verbose debug logging.

Tries APIs in order:
  1. Kpler AIS (REST)
  2. DataDocked AIS (REST, circular area search)
  3. Mock data fallback

Logs every step for easy debugging.
"""
import json
import os
import sys
import time
import urllib.request
import urllib.parse
from datetime import datetime
from pathlib import Path

# --- env loading ---
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:
    pass

# Bbox: South,West,North,East (lat, lon, lat, lon)
parts = os.getenv("AIS_BBOX", "17,68,23,76").split(",")
if len(parts) != 4:
    print("[probe_ais] ERROR: AIS_BBOX must have 4 comma-separated values")
    sys.exit(1)
_s, _w, _n, _e = (float(x) for x in parts)
LATMIN, LATMAX = _s, _n
LONMIN, LONMAX = _w, _e

# Center point for circular area APIs (fallback)
LAT_CENTER = (LATMIN + LATMAX) / 2.0
LON_CENTER = (LONMIN + LONMAX) / 2.0


def _log(msg: str) -> None:
    print(f"[probe_ais] {msg}", flush=True)


def _log_step(step: str, total: int, msg: str) -> None:
    print(f"\n[probe_ais] Step {step}/{total}: {msg}", flush=True)


def _fetch_kpler() -> list[dict] | None:
    _log_step(1, 3, "Trying Kpler AIS API...")
    try:
        import sys as _sys
        backend_path = Path(__file__).resolve().parent.parent / "backend"
        _sys.path.insert(0, str(backend_path))
        from app.services.ais_kpler import KplerAISService

        service = KplerAISService()
        url = (
            f"https://api.kpler.com/v2/maritime/ais-latest?"
            f"filter=BBOX(position,{LONMIN},{LATMIN},{LONMAX},{LATMAX})&"
            f"format=json&limit=100&fields=mmsi,longitude,latitude,sog,cog,heading,navStatus,vesselName"
        )
        _log(f"  URL: {url[:120]}...")

        positions = service.get_positions(LATMIN, LATMAX, LONMIN, LONMAX, limit=100)
        if positions:
            _log(f"  Result: HTTP OK, {len(positions)} vessels")
            return positions
        _log("  Result: 0 vessels returned")
        return None
    except Exception as e:
        _log(f"  FAILED: {type(e).__name__}: {e}")
        return None


def _fetch_datadocked() -> list[dict] | None:
    _log_step(2, 3, "Trying DataDocked AIS API...")
    try:
        import sys as _sys
        backend_path = Path(__file__).resolve().parent.parent / "backend"
        _sys.path.insert(0, str(backend_path))
        from app.services.ais_datadocked import DataDockedService

        service = DataDockedService()
        radius = 50
        url = (
            f"https://datadocked.com/api/vessels_operations/get-vessels-by-area?"
            f"latitude={LAT_CENTER:.1f}&longitude={LON_CENTER:.1f}&circle_radius={radius}"
        )
        _log(f"  URL: {url}")

        positions = service.get_positions(LAT_CENTER, LON_CENTER, radius)
        if positions:
            _log(f"  Result: HTTP OK, {len(positions)} vessels")
            return positions
        _log("  Result: 0 vessels returned")
        return None
    except Exception as e:
        _log(f"  FAILED: {type(e).__name__}: {e}")
        return None


def _generate_mock_data() -> list[dict]:
    _log_step(3, 3, "All APIs failed -> using MOCK data for demo purposes.")
    import random

    vessels = []
    for i in range(15):
        mmsi = 4190001 + i
        vessels.append({
            "MMSI": mmsi,
            "NAME": f"MOCK_VESSEL_{i:03d}",
            "LATITUDE": round(random.uniform(LATMIN, LATMAX), 6),
            "LONGITUDE": round(random.uniform(LONMIN, LONMAX), 6),
            "SOG": round(random.uniform(0, 20), 1),
            "COG": round(random.uniform(0, 360), 1),
            "HEADING": random.choice([511, round(random.uniform(0, 360))]),
            "NAVSTAT": random.choice([0, 1, 2, 3, 5]),
            "TYPE": 70,
            "DRAUGHT": round(random.uniform(5, 15), 1),
            "DEST": random.choice(["MUMBAI", "KANDLA", "MANGALORE", "COCHIN", "GOA", ""]),
            "ETA": "",
            "TIMESTAMP": datetime.utcnow().isoformat() + "Z",
        })

    _log(f"  Generated {len(vessels)} mock vessels in bbox")
    return vessels


def _print_sample(positions: list[dict]) -> None:
    _log(f"\nSample output ({min(5, len(positions))} of {len(positions)}):")
    for i, p in enumerate(positions[:5]):
        _log(
            f"  [{i+1}] MMSI={p.get('MMSI')} "
            f"ship={p.get('NAME', '?')!r} "
            f"lat={p.get('LATITUDE')} lon={p.get('LONGITUDE')} "
            f"speed={p.get('SOG')} course={p.get('COG')}"
        )
    if len(positions) > 5:
        _log(f"  ... and {len(positions)-5} more")


def main() -> None:
    _log("=" * 64)
    _log("AIS Data Probe")
    _log("BBox: S{} W{} N{} E{} -> lat[{},{}] lon[{},{}]".format(
        LATMIN, LONMIN, LATMAX, LONMAX, LATMIN, LATMAX, LONMIN, LONMAX
    ))
    _log("=" * 64)

    t0 = time.time()
    positions = _fetch_kpler()

    if positions is None:
        positions = _fetch_datadocked()

    if positions is None:
        positions = _generate_mock_data()

    elapsed = time.time() - t0
    if positions:
        _print_sample(positions)
        _log(f"\n[probe_ais] SUCCESS: retrieved {len(positions)} vessel positions in {elapsed:.2f}s")
    else:
        _log("\n[probe_ais] ERROR: no positions available")
        sys.exit(1)


if __name__ == "__main__":
    main()
