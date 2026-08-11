"""Record 2-4h of live AIS traffic into scripts/data/ais_log.jsonl.

If AISSTREAM_KEY is configured, records real AISStream WebSocket traffic.
Otherwise generates realistic mock AISStream messages.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Ensure backend package is importable when running from repo root.
BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DEFAULT_BBOX = (17.0, 68.0, 23.0, 76.0)
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "data" / "ais_log.jsonl"
MMSI_START = 4190001

VESSEL_TYPES = [
    (70, 0.25),
    (80, 0.20),
    (60, 0.15),
    (30, 0.20),
    (37, 0.10),
    (35, 0.10),
]


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _bbox_center(bbox):
    s, w, n, e = bbox
    return ((s + n) / 2.0, (w + e) / 2.0)


def _random_vessel_profile():
    vtype = random.choices([v[0] for v in VESSEL_TYPES], weights=[v[1] for v in VESSEL_TYPES])[0]
    mmsi = random.randint(MMSI_START, MMSI_START + 999)
    name = f"MOCK_{vtype}_{mmsi}"
    return {"MMSI": mmsi, "NAME": name, "TYPE": vtype}


def _speed_for_type(vtype):
    if vtype == 80:
        return random.uniform(10.0, 16.0)
    if vtype == 70:
        return random.uniform(12.0, 18.0)
    if vtype == 60:
        return random.uniform(15.0, 22.0)
    if vtype == 30:
        return random.uniform(3.0, 8.0)
    return random.uniform(5.0, 14.0)


def _generate_mock_track(vessel, duration_minutes, bbox, start_ts):
    center = _bbox_center(bbox)
    lat = center[0] + random.uniform(-1.5, 1.5)
    lon = center[1] + random.uniform(-1.5, 1.5)
    lat = _clamp(lat, 17.0, 23.0)
    lon = _clamp(lon, 68.0, 76.0)

    speed = _speed_for_type(vessel["TYPE"])
    course = random.uniform(0.0, 360.0)
    interval_sec = random.choice([5, 10, 15, 20])
    steps = max(1, int(duration_minutes * 60 / interval_sec))

    msgs = []
    for i in range(steps):
        ts = start_ts + timedelta(seconds=i * interval_sec)
        drift_km = speed * (interval_sec / 3600.0) * 1.852
        dlat = (drift_km / 111.0) * math.cos(math.radians(course))
        dlon = (drift_km / (111.0 * math.cos(math.radians(lat)))) * math.sin(math.radians(course))
        lat = _clamp(lat + dlat, 17.0, 23.0)
        lon = _clamp(lon + dlon, 68.0, 76.0)
        course = (course + random.uniform(-5.0, 5.0)) % 360.0

        msgs.append({
            "MessageType": "PositionReport",
            "MetaData": {
                "MMSI": vessel["MMSI"],
                "ShipName": vessel["NAME"],
                "Timestamp": ts.isoformat().replace("+00:00", "Z"),
            },
            "Message": {
                "Latitude": round(lat, 6),
                "Longitude": round(lon, 6),
                "SpeedOverGround": int(speed * 10),
                "CourseOverGround": int(course * 10),
                "TrueHeading": int(course),
                "TurnRate": 0,
            },
        })
    return msgs


def _generate_mock_messages(duration_minutes, bbox):
    start_ts = datetime.now(UTC).replace(tzinfo=None)
    all_msgs = []
    vessel_count = random.randint(15, 30)
    vessels = [_random_vessel_profile() for _ in range(vessel_count)]
    for v in vessels:
        all_msgs.extend(_generate_mock_track(v, duration_minutes, bbox, start_ts))
    all_msgs.sort(key=lambda m: m.get("MetaData", {}).get("Timestamp", ""))
    return all_msgs


async def _record_live(duration_minutes: float, bbox, output: Path):
    """Try to record real AISStream traffic. Returns count or None on failure."""
    try:
        import websockets
    except ImportError:
        print("[record_ais] websockets not installed; falling back to mock")
        return None

    from app.config import settings
    key = settings.aisstream_key
    if not key:
        print("[record_ais] AISSTREAM_KEY not set; falling back to mock")
        return None

    url = "wss://stream.aisstream.io/v0/stream"
    sub = {
        "APIKey": key,
        "BoundingBoxes": [[[bbox[0], bbox[1]], [bbox[2], bbox[3]]]],
        "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
    }
    start = datetime.now(UTC)
    end = start + timedelta(minutes=duration_minutes)
    count = 0
    output.parent.mkdir(parents=True, exist_ok=True)
    fh = output.open("a", encoding="utf-8")
    try:
        async with websockets.connect(url, ping_interval=20) as ws:
            await ws.send(json.dumps(sub))
            while datetime.now(UTC) < end:
                raw = await asyncio.wait_for(ws.recv(), timeout=30)
                try:
                    obj = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                kind = obj.get("MessageType") or obj.get("MetaType") or ""
                if kind not in ("PositionReport", "ShipStaticData"):
                    continue
                fh.write(json.dumps(obj, separators=(",", ":")) + "\n")
                fh.flush()
                count += 1
                if count % 100 == 0:
                    print(f"[record_ais] live count={count}")
    except Exception as exc:
        print(f"[record_ais] live failed: {exc}")
        return None
    finally:
        fh.close()
    print(f"[record_ais] recorded {count} live messages -> {output}")
    return count


def _record_mock(duration_minutes: float, output: Path):
    msgs = _generate_mock_messages(duration_minutes, DEFAULT_BBOX)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as fh:
        for obj in msgs:
            fh.write(json.dumps(obj, separators=(",", ":")) + "\n")
    print(f"[record_ais] wrote {len(msgs)} mock messages -> {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Record AIS traffic to JSONL")
    parser.add_argument("--duration", type=float, default=2.0, help="hours to record")
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT), help="output JSONL path")
    parser.add_argument("--mock", action="store_true", help="force mock mode")
    args = parser.parse_args()

    output = Path(args.output)
    duration_minutes = args.duration * 60.0
    if args.mock:
        _record_mock(duration_minutes, output)
        return

    count = asyncio.run(_record_live(duration_minutes, DEFAULT_BBOX, output))
    if count is None:
        _record_mock(duration_minutes, output)


if __name__ == "__main__":
    main()
