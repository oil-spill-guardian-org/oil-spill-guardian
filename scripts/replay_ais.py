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

from app.db.session import SessionLocal
from app.services.ais_ingestor import ingest_message
from app.services.replay import load_replay_control

# How often the replay loop re-reads REPLAY_SPEED / REPLAY_PAUSED from
# app_settings so presenter changes from the Timeline page (Task 6.7) apply
# almost immediately.
CONTROL_TICK_SECONDS = 0.25

DEFAULT_LOG = Path(__file__).resolve().parent / "data" / "ais_log.jsonl"
SCENARIOS_DIR = Path(__file__).resolve().parent / "data" / "scenarios"
DEFAULT_API_BASE = "http://localhost:8000"
SCENARIO_LETTERS = ("A", "B", "C")


def _load_scenario(letter: str) -> tuple[Path, float, datetime | None]:
    """Resolve (log_path, default_speed, trigger_dt) for scenario A/B/C."""
    log = SCENARIOS_DIR / f"{letter.upper()}.jsonl"
    if not log.exists():
        raise SystemExit(f"[replay_ais] scenario {letter} log not found: {log}")
    speed = 10.0
    trigger: datetime | None = None
    meta_path = SCENARIOS_DIR / f"{letter.upper()}.meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            speed = float(meta.get("speed_hint", speed))
            raw = meta.get("trigger_ts")
            if raw:
                trigger = _parse_ts({"MetaData": {"Timestamp": raw}})
        except (ValueError, OSError):
            pass
    return log, speed, trigger


def _load_all_scenarios() -> list[tuple[str, Path, float, datetime | None]]:
    """Resolve (letter, log_path, speed, trigger_dt) for every scenario."""
    out: list[tuple[str, Path, float, datetime | None]] = []
    for l in SCENARIO_LETTERS:
        try:
            log, speed, trigger = _load_scenario(l)
        except SystemExit as exc:
            print(f"[replay_ais] {exc}")
            continue
        out.append((l, log, speed, trigger))
    return out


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


async def _live_control() -> tuple[float | None, bool]:
    """Presenter transport state from app_settings (speed or None, paused)."""
    async with SessionLocal() as session:
        control = await load_replay_control(session)
    return control.speed, control.paused


async def _await_control_sleep(delta_sec: float, fallback_speed: float) -> None:
    """Sleep ``delta_sec`` of *replay time* at the live speed, honouring pause.

    Re-reads REPLAY_SPEED / REPLAY_PAUSED every tick so the presenter clicking
    1x/2x/4x/8x or pausing from the Timeline page changes the cadence live.
    While paused the loop holds (and keeps re-checking) so nothing is ingested.
    """
    if delta_sec <= 0:
        return
    while True:
        live_speed, paused = await _live_control()
        if paused:
            await asyncio.sleep(CONTROL_TICK_SECONDS)
            continue
        effective = live_speed if live_speed is not None else fallback_speed
        target = delta_sec / effective
        if target <= CONTROL_TICK_SECONDS:
            if target > 0:
                await asyncio.sleep(target)
            return
        await asyncio.sleep(CONTROL_TICK_SECONDS)
        delta_sec -= CONTROL_TICK_SECONDS * effective


async def replay(
    path: Path, speed: float, api_base: str, trigger_dt: datetime | None = None
) -> None:
    if not path.exists():
        raise SystemExit(f"[replay_ais] log not found: {path}")

    with path.open("r", encoding="utf-8") as fh:
        lines = [line.strip() for line in fh if line.strip()]

    first_ts: datetime | None = None
    prev_ts: datetime | None = None
    wall_start = datetime.now(UTC)
    written = 0
    anomaly_triggered = False
    target_msg_time = 75.0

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
            # Paced at the live REPLAY_SPEED from app_settings (Task 6.7);
            # honours the presenter's pause without dropping the delta.
            await _await_control_sleep(delta_sec, speed)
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
            # Trigger on the per-scenario anomaly message when configured,
            # otherwise fall back to the default ~75s message-time mark.
            if trigger_dt is not None:
                fired = ts >= trigger_dt and wall_elapsed >= 5.0
            else:
                msg_elapsed = (ts - first_ts).total_seconds()
                fired = msg_elapsed >= target_msg_time and wall_elapsed >= 5.0
            if fired:
                anomaly_triggered = True
                print("[replay_ais] triggering anomaly + fusion passes")
                try:
                    await _call_api(f"{api_base}/api/anomalies/run")
                    await _call_api(f"{api_base}/api/anomalies/fuse")
                except Exception as exc:
                    print(f"[replay_ais] api trigger failed: {exc}")

                print(f"[replay_ais] done. total_written={written}")
    return written


async def replay_multiple(
    scenarios: list[tuple[str, Path, float, datetime | None]],
    api_base: str,
    switch_interval: float = 0.5,
) -> None:
    """Replay several scenarios in sequence, triggering each anomaly in turn."""
    total_written = 0
    for idx, (letter, path, speed, trigger_dt) in enumerate(scenarios, start=1):
        print(
            f"[replay_ais] ----- switching to scenario {letter} "
            f"({idx}/{len(scenarios)}) -----\""
        )
        total_written += await replay(path, speed, api_base, trigger_dt)
        if switch_interval > 0 and idx < len(scenarios):
            await asyncio.sleep(switch_interval)
    print(f"[replay_ais] all scenarios replayed. total_written={total_written}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=str, default=None, help="log path (default: scenario or main log)")
    parser.add_argument("--scenario", type=str, default=None, help="A | B | C curated scenario")
    parser.add_argument("--speed", type=float, default=None, help="replay speed multiplier")
    parser.add_argument("--api-base", type=str, default=DEFAULT_API_BASE)
    args = parser.parse_args()

    trigger_dt: datetime | None = None
    if args.scenario:
        log, speed_hint, trigger_dt = _load_scenario(args.scenario)
        path = Path(args.input) if args.input else log
        speed = args.speed if args.speed is not None else speed_hint
    else:
        path = Path(args.input) if args.input else DEFAULT_LOG
        speed = args.speed if args.speed is not None else 10.0

    print(f"[replay_ais] scenario={args.scenario or 'default'} path={path} speed={speed}x")
    asyncio.run(replay(path, speed, args.api_base, trigger_dt))


if __name__ == "__main__":
    main()
