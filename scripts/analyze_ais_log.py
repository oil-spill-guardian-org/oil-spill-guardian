"""Scan ais_log.jsonl for natural anomalies; synthesize a tanker stop if needed.

Outputs:
  - Curated ais_log.jsonl with timestamps shifted so the anomaly fires at ~75s.
  - demo_meta.json describing the synthetic anomaly location.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.anomaly_detector import (
    ANOMALY_RULES,
    evaluate_vessel,
)

DEFAULT_LOG = Path(__file__).resolve().parent / "data" / "ais_log.jsonl"
SYNTH_MMSI = 9990001
TARGET_ANOMALY_SECONDS = 75


def _parse_ts(iso: str) -> datetime | None:
    try:
        s = iso.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC).replace(tzinfo=None)
    except Exception:
        return None


def _extract_position_report(obj: dict) -> dict | None:
    kind = obj.get("MessageType") or obj.get("MetaType") or ""
    if kind != "PositionReport":
        return None
    body = obj.get("Message") or {}
    meta = obj.get("MetaData") or {}
    mmsi = body.get("MMSI") if body.get("MMSI") is not None else meta.get("MMSI")
    lat = body.get("Latitude")
    lon = body.get("Longitude")
    if mmsi is None or lat is None or lon is None:
        return None
    try:
        mmsi = int(mmsi)
    except (TypeError, ValueError):
        return None
    try:
        sog = float(body.get("SpeedOverGround", 0)) / 10.0
    except (TypeError, ValueError):
        sog = None
    try:
        cog = float(body.get("CourseOverGround", 0)) / 10.0
    except (TypeError, ValueError):
        cog = None
    try:
        heading = float(body.get("TrueHeading", 0))
        if heading == 511.0:
            heading = None
    except (TypeError, ValueError):
        heading = None
    ts = _parse_ts(meta.get("Timestamp") or body.get("Timestamp") or "")
    if ts is None:
        return None
    return {
        "mmsi": mmsi,
        "lat": float(lat),
        "lon": float(lon),
        "speed": sog,
        "course": cog,
        "heading": heading,
        "recorded_at": ts,
    }


def _load_series(path: Path):
    """Return {mmsi: [sorted PositionPoint-like dicts]} from JSONL."""
    series: dict[int, list[dict]] = {}
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            p = _extract_position_report(obj)
            if p is None:
                continue
            series.setdefault(p["mmsi"], []).append(p)
    for pts in series.values():
        pts.sort(key=lambda p: p["recorded_at"])
    return series


def _find_natural_anomaly(series: dict[int, list[dict]]):
    cfg = dict(ANOMALY_RULES)
    for mmsi, pts in series.items():
        class _P:
            def __init__(self, d):
                self.ais_pos_id = 0
                self.mmsi = d["mmsi"]
                self.lat = d["lat"]
                self.lon = d["lon"]
                self.speed = d["speed"]
                self.course = d["course"]
                self.heading = d["heading"]
                self.recorded_at = d["recorded_at"]
        fake = [_P(p) for p in pts]
        hits, _ = evaluate_vessel(fake, cfg)
        if hits:
            return mmsi, fake
    return None, None


def _synthesize_tanker_stop(center_lat: float, center_lon: float, anomaly_ts: datetime):
    """Return a short tanker-stop track where the stop fires at anomaly_ts."""
    msgs = []
    base = anomaly_ts - timedelta(seconds=TARGET_ANOMALY_SECONDS)

    def _make(ts, sog_kn, cog):
        return {
            "MessageType": "PositionReport",
            "MetaData": {
                "MMSI": SYNTH_MMSI,
                "ShipName": "SYNTH_TANKER",
                "Timestamp": ts.isoformat().replace("+00:00", "Z"),
            },
            "Message": {
                "Latitude": round(center_lat, 6),
                "Longitude": round(center_lon, 6),
                "SpeedOverGround": int(sog_kn * 10),
                "CourseOverGround": int(cog * 10),
                "TrueHeading": int(cog),
                "TurnRate": 0,
            },
        }

    cog = random.uniform(0, 360)
    steps = max(2, min(TARGET_ANOMALY_SECONDS // 15, TARGET_ANOMALY_SECONDS))
    interval = max(1, TARGET_ANOMALY_SECONDS // steps)
    for i in range(steps):
        ts = base + timedelta(seconds=i * interval)
        msgs.append(_make(ts, 12.0, cog))
    msgs.append(_make(anomaly_ts, 0.0, cog))

    return msgs


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=str, default=str(DEFAULT_LOG))
    parser.add_argument("--output", type=str, default=str(DEFAULT_LOG))
    parser.add_argument("--meta-out", type=str, default=str(DEFAULT_LOG.parent / "demo_meta.json"))
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    meta_path = Path(args.meta_out)

    series = _load_series(input_path)
    result = _find_natural_anomaly(series)
    natural_found = result[0] is not None

    # Always prepend a synthetic tanker stop to GUARANTEE an anomaly at ~75s.
    lats = [p["lat"] for pts in series.values() for p in pts]
    lons = [p["lon"] for pts in series.values() for p in pts]
    if not lats:
        center_lat, center_lon = 20.0, 72.0
    else:
        center_lat = sum(lats) / len(lats)
        center_lon = sum(lons) / len(lons)

    synth_msgs = _synthesize_tanker_stop(
        center_lat,
        center_lon,
        datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=TARGET_ANOMALY_SECONDS),
    )
    anomaly_mmsi = SYNTH_MMSI
    anomaly_lat = center_lat
    anomaly_lon = center_lon
    anomaly_ts = synth_msgs[0]["MetaData"]["Timestamp"]
    if natural_found:
        print("[analyze_ais_log] natural anomaly also present; keeping synthetic for timing")
    else:
        print("[analyze_ais_log] no natural anomaly; synthesized tanker stop")

    # Build curated log: synthetic anomaly messages first (shifted to t=0),
    # then original messages shifted by the same offset.
    first_synth_ts = _parse_ts(synth_msgs[0]["MetaData"]["Timestamp"])
    if first_synth_ts is not None:
        offset = first_synth_ts - datetime.now(UTC).replace(tzinfo=None)
    else:
        offset = None

    curated = []
    for msg in synth_msgs:
        ts = _parse_ts(msg["MetaData"]["Timestamp"])
        if ts is not None and offset is not None:
            ts = ts - offset
        msg = dict(msg)
        msg["MetaData"] = dict(msg["MetaData"])
        msg["MetaData"]["Timestamp"] = ts.isoformat().replace("+00:00", "Z")
        curated.append(msg)

    with input_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = dict(obj)
            ts_raw = msg.get("MetaData", {}).get("Timestamp") or msg.get("Message", {}).get("Timestamp")
            ts = _parse_ts(ts_raw) if ts_raw else None
            if ts is not None and offset is not None:
                ts = ts - offset
            if ts is not None:
                md = dict(msg.get("MetaData") or {})
                md["Timestamp"] = ts.isoformat().replace("+00:00", "Z")
                msg["MetaData"] = md
            curated.append(msg)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as fh:
        for msg in curated:
            fh.write(json.dumps(msg, separators=(",", ":")) + "\n")

    meta = {
        "mmsi": anomaly_mmsi,
        "lat": anomaly_lat,
        "lon": anomaly_lon,
        "detected_at": anomaly_ts,
        "synthetic": not natural_found,
        "natural_found": natural_found,
    }
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    with meta_path.open("w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)

    print(f"[analyze_ais_log] curated {len(curated)} messages -> {output_path}")
    print(f"[analyze_ais_log] meta -> {meta_path}")


if __name__ == "__main__":
    main()