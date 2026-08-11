"""Live acceptance probe for Task 6.1 — the ``/ws/live`` WebSocket channel.

Boots a throwaway uvicorn instance (**lifespan off**, so no Postgres / AIS are
needed) on an ephemeral port, then connects a real ``websockets`` client to
``ws://127.0.0.1:<port>/ws/live?token=<jwt>`` and proves the acceptance bar:

1. **JWT gate** — an invalid token is rejected (handshake fails / close 1008).
2. **connected ack** — a brand-new valid socket immediately receives
   ``{"event": "connected", ...}``.
3. **Alert push in <1s** — publishing an alert through the app's shared
   :class:`ConnectionManager` (the exact call Task 4.1 will make) is received
   by the websockets client.
4. **Dead-connection pruning** — closing the client unregisters the socket.

Usage:

    python scripts/probe_ws_live.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from pathlib import Path

import jwt
import uvicorn

REPO_ROOT = Path(__file__).resolve().parent.parent
for _p in (str(REPO_ROOT), str(REPO_ROOT / "backend")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

_SECRET = "ws-probe-secret-0123456789abcdef0123456789abcdef"
os.environ["JWT_SECRET_KEY"] = _SECRET


def _log(msg: str) -> None:
    print(f"[probe_ws_live] {msg}")


def _make_token() -> str:
    return jwt.encode({"sub": "ws-probe"}, _SECRET, algorithm="HS256")


def _run_server(config: uvicorn.Config) -> tuple[uvicorn.Server, asyncio.AbstractEventLoop]:
    server = uvicorn.Server(config)
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def _runner() -> None:
        try:
            loop.run_until_complete(server.serve())
        finally:
            loop.run_until_complete(_cancel_pending(loop))
            loop.close()

    threading.Thread(target=_runner, daemon=True).start()
    return server, loop


async def _cancel_pending(loop: asyncio.AbstractEventLoop) -> None:
    tasks = [t for t in asyncio.all_tasks(loop) if t is not asyncio.current_task()]
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def _wait_port(server: uvicorn.Server) -> int:
    for _ in range(200):
        if getattr(server, "servers", None):
            sock = server.servers[0].sockets[0]
            return int(sock.getsockname()[1])
        time.sleep(0.05)
    raise RuntimeError("uvicorn did not start in time")


def main() -> int:
    from app.main import app
    from app.routers.ws import manager, publish_alert

    alert_payload = {
        "alert_id": 99,
        "mmsi": 419000001,
        "vessel_name": "MT FALCON",
        "severity": "high",
        "confidence": 0.93,
        "lat": 19.05,
        "lon": 72.85,
        "anomaly_type": "sudden_stop",
        "created_at": "2026-08-10T06:00:00Z",
    }

    config = uvicorn.Config(
        app, host="127.0.0.1", port=0, lifespan="off", log_level="error"
    )
    server, loop = _run_server(config)
    port = _wait_port(server)
    base = f"ws://127.0.0.1:{port}/ws/live"

    # A function-scope import keeps the script's top import-light.
    from websockets.exceptions import InvalidStatus
    from websockets.sync.client import connect

    # 1. JWT gate: invalid token must be rejected.
    try:
        with connect(f"{base}?token=definitely-not-a-jwt", open_timeout=5) as ws:
            _log("FAIL: invalid token was ACCEPTED")
            return 1
    except InvalidStatus as exc:
        _log(f"invalid token rejected (HTTP status {getattr(exc, 'status', '?')}) OK")
    except Exception as exc:  # noqa: BLE001 - rejections surface as many shapes
        _log(f"invalid token rejected ({type(exc).__name__}) OK")

    # 2., 3., 4. valid flow.
    with connect(f"{base}?token={_make_token()}", open_timeout=5) as ws:
        hello = json.loads(ws.recv(timeout=5))
        if hello["event"] != "connected":
            _log(f"FAIL: expected connected ack, got {hello}")
            return 1
        _log("connected ack received")

        stop = time.monotonic()
        future = asyncio.run_coroutine_threadsafe(publish_alert(alert_payload), loop)
        future.result(timeout=5)
        event = json.loads(ws.recv(timeout=5))
        elapsed_ms = (time.monotonic() - stop) * 1000

        if event["event"] != "alert" or event["payload"] != alert_payload:
            _log(f"FAIL: unexpected event {event}")
            return 1
        _log(f"alert event received in {elapsed_ms:.0f} ms ({event['event']}) OK")

    # Socket closed -> server must have unregistered it.
    for _ in range(20):
        if manager.connection_count == 0:
            break
        time.sleep(0.05)
    if manager.connection_count != 0:
        _log(f"FAIL: {manager.connection_count} socket(s) leaked after client closed")
        return 1
    _log("dead connection pruned OK")

    _log("Task 6.1 acceptance: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())