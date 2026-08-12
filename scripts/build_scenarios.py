"""Build the 3 curated offline scenarios (A/B/C) for redundancy.

Each scenario is a self-contained JSONL replay log whose anomaly is *guaranteed*
to fire, timed so it lands roughly 60-90s into the replay, and paired with a
dedicated cached SAR scene (seeded by prepare_offline_demo.py).

  A  sudden_stop    near coast     (primary)   severity high
  B  gone_dark      mid-ocean                 severity high
  C  heading_change in shipping lane          severity low

The generator asserts (against the real Task 2.2 evaluate_vessel) that each log
actually produces its intended anomaly type before writing it.

Outputs (scripts/data/scenarios/):
  A.jsonl / B.jsonl / C.jsonl     - curated replay logs
  A.meta.json / B.meta.json / ... - per-scenario metadata for the replay +
                                     scene seeding
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.anomaly_detector import ANOMALY_RULES, evaluate_vessel  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent / "data" / "scenarios"

# Timestamps are relative to a fixed capture base so recorded_at stays within the
# detector's 30-min rolling window once replayed.
BASE = datetime.now(UTC).replace(tzinfo=None)


@dataclass
class Scenario:
    name: str
    mmsi: int
    anomaly_type: str
    lat: float
    lon: float
    speed_hint: float
    trigger_ts: datetime
    messages: list[dict]


def _make(
    mmsi: int,
    ts: datetime,
    lat: float,
    lon: float,
    sog_kn: float,
    cog_deg: float,
    heading: float | None = None,
    name: str = "SCEN",
) -> dict:
    return {
        "MessageType": "PositionReport",
        "MetaData": {
            "MMSI": mmsi,
            "ShipName": name,
            "Timestamp": ts.isoformat().replace("+00:00", "Z"),
        },
        "Message": {
            "Latitude": round(lat, 6),
            "Longitude": round(lon, 6),
            "SpeedOverGround": int(sog_kn * 10),
            "CourseOverGround": int(cog_deg * 10),
            "TrueHeading": int(heading if heading is not None else cog_deg),
            "TurnRate": 0,
        },
    }
# --- scenario A: sudden_stop near coast ----------------------------------------
def build_a() -> Scenario:
    mmsi = 9990001
    lat, lon = 19.05, 72.60  # coastal, ~15km offshore of Mumbai
    t = BASE
    msgs: list[dict] = []
    # background vessels (benign, steady) keep the early phase lively.
    for i, b in enumerate(((19.20, 72.80), (18.95, 72.40))):
        for k in range(0, 4):
            bt = t + timedelta(seconds=15 * k)
            msgs.append(_make(1000000 + i, bt, b[0] + k * 0.01, b[1], 11.0, 45.0, 45.0, "BENIGN"))
    # anomaly vessel transits 12kn, then stops at ~75s.
    cog = 60.0
    msgs.append(_make(mmsi, t + timedelta(seconds=30), lat, lon, 12.0, cog, cog, "TANKER_A"))
    msgs.append(_make(mmsi, t + timedelta(seconds=45), lat, lon, 12.0, cog, cog, "TANKER_A"))
    msgs.append(_make(mmsi, t + timedelta(seconds=60), lat, lon, 12.0, cog, cog, "TANKER_A"))
    stop_ts = t + timedelta(seconds=75)
    msgs.append(_make(mmsi, stop_ts, lat, lon, 0.0, cog, cog, "TANKER_A"))
    return Scenario("A", mmsi, "sudden_stop", lat, lon, 10.0, stop_ts, msgs)


# --- scenario B: gone_dark mid-ocean -------------------------------------------
def build_b() -> Scenario:
    mmsi = 9990002
    lat, lon = 18.00, 70.50  # mid-ocean, away from coast
    t = BASE
    before_ts = t - timedelta(seconds=120)
    # background vessels (a couple) keep the map alive across the gap.
    bg: list[dict] = []
    for i, b in enumerate(((18.30, 70.80), (17.70, 70.20))):
        for k, mt in enumerate((0, 8, 16)):
            bt = t + timedelta(minutes=mt)
            bg.append(_make(1100000 + i, bt, b[0], b[1] + k * 0.02, 12.0, 90.0, 90.0, "BENIGN"))

    # Anomaly vessel: last report, then silent for >30 min, reappears far off the
    # dead-reckoned projection (course due east, ~14kn) => gone_dark.
    prev = _make(mmsi, before_ts, lat, lon, 14.0, 90.0, 90.0, "CARGO_B")
    after_ts = before_ts + timedelta(minutes=31)  # 31 min gap > 30 min
    # Reappear ~110km east; dead-reckoned position is only ~13km east -> big offset.
    cur = _make(mmsi, after_ts, lat, lon + 1.0, 13.0, 90.0, 90.0, "CARGO_B")
    msgs = [prev] + bg + [cur]
    return Scenario("B", mmsi, "gone_dark", lat, lon, 24.0, after_ts, msgs)


# --- scenario C: heading_change in shipping lane ------------------------------
def build_c() -> Scenario:
    mmsi = 9990003
    lat, lon = 19.80, 71.40  # busy shipping lane off the shelf
    t = BASE
    msgs: list[dict] = []
    for i, b in enumerate(((19.95, 71.60), (19.65, 71.20))):
        for k in range(0, 4):
            bt = t + timedelta(seconds=15 * k)
            msgs.append(_make(1200000 + i, bt, b[0] + k * 0.01, b[1], 10.0, 30.0, 30.0, "BENIGN"))
    # Sharp turn >45deg within 2 min while steaming >8kn -> heading_change.
    cog = 20.0
    msgs.append(_make(mmsi, t + timedelta(seconds=45), lat, lon, 14.0, cog, cog, "TANKER_C"))
    msgs.append(_make(mmsi, t + timedelta(seconds=60), lat, lon, 14.0, cog, cog, "TANKER_C"))
    turn_ts = t + timedelta(seconds=75)
    msgs.append(_make(mmsi, turn_ts, lat, lon, 14.0, cog + 90.0, cog + 90.0, "TANKER_C"))
    return Scenario("C", mmsi, "heading_change", lat, lon, 10.0, turn_ts, msgs)
# --- verification ---------------------------------------------------------------
def _to_points(s: Scenario):
    pts = []
    for m in s.messages:
        body = m["Message"]
        meta = m["MetaData"]
        try:
            ts = datetime.fromisoformat(meta["Timestamp"].replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=UTC)
        except (TypeError, ValueError):
            continue
        heading = body.get("TrueHeading")
        pts.append(
            type(
                "_P",
                (),
                {
                    "ais_pos_id": 0,
                    "mmsi": int(meta["MMSI"]),
                    "lat": float(body["Latitude"]),
                    "lon": float(body["Longitude"]),
                    "speed": float(body["SpeedOverGround"]) / 10.0,
                    "course": float(body["CourseOverGround"]) / 10.0,
                    "heading": None if heading is None or float(heading) == 511 else float(heading),
                    "recorded_at": ts,
                },
            )()
        )
    grouped: dict[int, list] = {}
    for p in pts:
        grouped.setdefault(p.mmsi, []).append(p)
    for g in grouped.values():
        g.sort(key=lambda p: p.recorded_at)
    return grouped


def _verify(s: Scenario) -> None:
    grouped = _to_points(s)
    types: list[str] = []
    for mmsi, series in grouped.items():
        hits, _ = evaluate_vessel(series, dict(ANOMALY_RULES))
        for h in hits:
            if h.vessel_id == s.mmsi and h.type.startswith(s.anomaly_type):
                types.append(h.type)
    if s.anomaly_type not in types:
        raise SystemExit(
            f"[build_scenarios] scenario {s.name} did NOT produce {s.anomaly_type!r}; got {types}"
        )
    print(f"[build_scenarios] scenario {s.name} verified: {s.anomaly_type} detected")


def _write(s: Scenario) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log_path = OUT_DIR / f"{s.name}.jsonl"
    with log_path.open("w", encoding="utf-8") as fh:
        for m in s.messages:
            fh.write(json.dumps(m, separators=(",", ":")) + "\n")
    meta = {
        "scenario": s.name,
        "mmsi": s.mmsi,
        "anomaly_type": s.anomaly_type,
        "lat": s.lat,
        "lon": s.lon,
        "trigger_ts": s.trigger_ts.isoformat().replace("+00:00", "Z"),
        "scene": f"scenario_{s.name.lower()}",
        "speed_hint": s.speed_hint,
    }
    meta_path = OUT_DIR / f"{s.name}.meta.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[build_scenarios] wrote {s.name} -> {log_path}")


def main() -> None:
    scenarios = [build_a(), build_b(), build_c()]
    for s in scenarios:
        _verify(s)
        _write(s)


if __name__ == "__main__":
    main()