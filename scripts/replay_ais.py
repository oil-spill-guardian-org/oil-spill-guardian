"""Replay ais_log.jsonl through the exact same ingest_message() at 5-20x speed.

Set REPLAY=1 in the environment before running so the FastAPI app does not
start its own live ingestor.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Must be set before importing app modules so lifespan skips the live ingestor.
os.environ.setdefault("REPLAY", "1")

from app.services.ais_ingestor import ingest_message

DEFAULT_LOG = Path(__file__).resolve().parent / "data" / "ais_log.jsonl"
DEFAULT_API_BASE = "http://localhost:8000"


def _parse_ts(obj: dict) -> datetime | None:
    for key in ("Timestamp",):
        raw = obj.get("MetaData", {}).get(key) or obj.get("Message", {}).get(key)
        if raw:
            try:
                s = raw.replace("Z", "+00:00")
                dt = datetime.fromisoformat(s)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=UTC)
                return dt.astimezone(UTC).replace(tzinfo=None)
            except Exception:
                pass
    return None


async def _call_api(url: str):
    import httpx
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.get(url)
        r.raise_for_status()
        return r.json()


async def replay(path: Path, speed: float, api_base: str) -> None:
    if not path.exists():
        raise SystemExit(f"[replay_ais] log not found: {path}")

    with path.open("r", encoding="utf-8") as fh:
        lines = [line.strip() for line in fh if line.strip()]

    first_ts: datetime | None = None
    prev_ts: datetime | None = None
    wall_start = datetime.now(UTC)
    written = 0
    anomaly_triggered = False

    for idx, line in enumerate(lines):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue

        ts = _parse_ts(obj)
        if first_ts is None and ts is not None:
            first_ts = ts
        if prev_ts is not None and ts is not None:
            delta_sec = max(0.0, (ts - prev_ts).total_seconds())
            sleep_sec = delta_sec / speed
            if sleep_sec > 0:
                await asyncio.sleep(sleep_sec)
        prev_ts = ts

        try:
            n = await ingest_message(obj)
        except Exception as exc:
            print(f"[replay_ais] ingest failed at line {idx}: {exc}")
            continue
        written += n

        if idx % 200 == 0:
            print(f"[replay_ais] progress: line={idx} written={written}")

        if not anomaly_triggered and first_ts is not None and ts is not None:
            wall_elapsed = (datetime.now(UTC) - wall_start).total_seconds()
            msg_elapsed = (ts - first_ts).total_seconds()
            target_msg_time = 75.0
            if msg_elapsed >= target_msg_time and wall_elapsed >= 5.0:
                anomaly_triggered = True
                print("[replay_ais] triggering anomaly + fusion passes")
                try:
                    await _call_api(f"{api_base}/api/anomalies/run")
                    await _call_api(f"{api_base}/api/anomalies/fuse")
                except Exception as exc:
                    print(f"[replay_ais] api trigger failed: {exc}")

    print(f"[replay_ais] done. total_written={written}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=str, default=str(DEFAULT_LOG))
    parser.add_argument("--speed", type=float, default=10.0, help="replay speed multiplier")
    parser.add_argument("--api-base", type=str, default=DEFAULT_API_BASE)
    args = parser.parse_args()
    asyncio.run(replay(Path(args.input), args.speed, args.api_base))


if __name__ == "__main__":
    main()
