"""Throwaway probe for AISStream.io - connects to the live ship-data websocket
and prints the first N PositionReports (Mumbai demo box).

Reads AISSTREAM_KEY / AIS_BBOX from .env. For info only, never committed with keys.
"""
import asyncio
import json
import os
from pathlib import Path

import websockets

# --- env loading (python-dotenv is available in the backend venv) ---
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:
    pass

API_KEY = os.getenv("AISSTREAM_KEY", "")
WEST, SOUTH, EAST, NORTH = (float(x) for x in os.getenv("AIS_BBOX", "17,68,23,76").split(","))
URL = "wss://stream.aisstream.io/v0/stream"
TARGET = 5


async def main() -> None:
    subscribe = {
        "APIKey": API_KEY,
        "BoundingBoxes": [[[WEST, SOUTH], [EAST, NORTH]]],
        "FilterMessageTypes": ["PositionReport"],
    }
    print(f"[probe_ais] connecting to {URL}")
    print(f"[probe_ais] bounding box: W{WEST} S{SOUTH} E{EAST} N{NORTH}")
    async with websockets.connect(URL, open_timeout=30) as ws:
        await ws.send(json.dumps(subscribe))
        print("[probe_ais] subscribed; waiting for PositionReports...\n")
        count = 0
        async for raw in ws:
            msg = json.loads(raw)
            if msg.get("MessageType") != "PositionReport":
                continue
            meta = msg.get("MetaData", {})
            pos = msg.get("Message", {}).get("PositionReport", {})
            count += 1
            print(
                f"[{count}/{TARGET}] MMSI={meta.get('MMSI')} "
                f"ship={meta.get('ShipName','?')!r} "
                f"lat={pos.get('Latitude')} lon={pos.get('Longitude')} "
                f"speed={pos.get('Sog')} course={pos.get('Cog')}"
            )
            if count >= TARGET:
                print(f"\n[probe_ais] SUCCESS: received {count} position reports")
                break


if __name__ == "__main__":
    asyncio.run(main())
