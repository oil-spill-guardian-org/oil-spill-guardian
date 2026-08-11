"""Tests for Task 6.1 — the live WebSocket channel (``/ws/live``).

Two layers:

* **Manager unit tests** — a fresh :class:`ConnectionManager` driven with fake
  sockets: fan-out, dead-socket pruning, per-vessel position throttling and the
  single shared heartbeat.
* **Endpoint tests** — the real router mounted on a bare FastAPI app via
  Starlette's ``TestClient``: JWT gate (missing / invalid / expired — close
  code 1008), the ``connected`` ack, and true end-to-end ``alert``/``anomaly``/
  ``position`` delivery to one or many real clients. The broadcast is driven on
  the app's own event loop through ``client.portal``, exactly like a producer
  would.
"""
from __future__ import annotations

import asyncio
import sys
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.routers.ws import (
    manager,
    publish_alert,
    publish_anomaly,
    publish_position,
)
from app.ws.manager import (
    EVENT_ALERT,
    EVENT_ANOMALY,
    EVENT_CONNECTED,
    ConnectionManager,
)

SECRET = "test-ws-secret-0123456789abcdef0123456789abcdef"
URL = "/ws/live"


def _make_token(*, expired: bool = False) -> str:
    claims = {"sub": "demo-operator", "role": "operator"}
    if expired:
        claims["exp"] = datetime.now(UTC) - timedelta(minutes=5)
        claims["iat"] = datetime.now(UTC) - timedelta(days=1)
    return jwt.encode(claims, SECRET, algorithm="HS256")


def _alert_payload() -> dict:
    return {
        "alert_id": 7,
        "mmsi": 419000001,
        "vessel_name": "MT FALCON",
        "severity": "high",
        "confidence": 0.93,
        "lat": 19.05,
        "lon": 72.85,
        "anomaly_type": "sudden_stop",
        "created_at": "2026-08-10T06:00:00Z",
    }


# ---------------------------------------------------------------------------
# manager unit tests (fresh instance + fake sockets)
# ---------------------------------------------------------------------------
class FakeSocket:
    """Minimal stand-in for a ``fastapi.WebSocket`` recording what it sends.

    ``fail_after`` lets a socket accept its ``connected`` ack and then die on
    the next send — like a real client dropping mid-session.
    """

    def __init__(self, *, fail_after: int = -1) -> None:
        self.sent: list[dict] = []
        self.accepted = False
        self._fail_after = fail_after
        self._sent_count = 0

    async def accept(self) -> None:
        self.accepted = True

    async def send_json(self, message: dict) -> None:
        self._sent_count += 1
        if 0 <= self._fail_after < self._sent_count:
            raise RuntimeError("connection lost")
        self.sent.append(message)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.accepted = False


async def test_connect_accepts_and_acks() -> None:
    mgr = ConnectionManager()
    sock = FakeSocket()
    await mgr.connect(sock)
    assert sock.accepted
    assert sock.sent == [{"event": EVENT_CONNECTED, "payload": {"id": id(sock)}}]
    assert mgr.connection_count == 1
    mgr.disconnect(sock)
    assert mgr.connection_count == 0


async def test_broadcast_fans_out_to_every_client() -> None:
    mgr = ConnectionManager()
    socks = [FakeSocket() for _ in range(3)]
    for sock in socks:
        await mgr.connect(sock)
    for sock in socks:
        sock.sent.clear()

    message = {"event": EVENT_ALERT, "payload": _alert_payload()}
    await mgr.broadcast(message)

    for sock in socks:
        assert sock.sent == [message]
    assert mgr.connection_count == 3


async def test_broadcast_prunes_dead_socket_but_keeps_others() -> None:
    mgr = ConnectionManager()
    live, dead = FakeSocket(), FakeSocket(fail_after=1)
    await mgr.connect(live)
    await mgr.connect(dead)
    live.sent.clear()

    await mgr.broadcast({"event": "ping", "payload": {}})

    assert dead not in mgr.active_connections
    assert live in mgr.active_connections
    assert live.sent == [{"event": "ping", "payload": {}}]
    assert mgr.connection_count == 1


async def test_broadcast_with_no_clients_is_a_noop() -> None:
    mgr = ConnectionManager()
    await mgr.broadcast_alert(_alert_payload())
    await mgr.broadcast_anomaly({"id": 1})
    assert True


async def test_position_events_are_throttled_per_key() -> None:
    mgr = ConnectionManager()
    sock = FakeSocket()
    await mgr.connect(sock)
    sock.sent.clear()

    await mgr.broadcast_position(
        {"mmsi": 1, "lat": 19.0}, key="mmsi-1", interval_seconds=0.15
    )
    await mgr.broadcast_position(
        {"mmsi": 1, "lat": 19.1}, key="mmsi-1", interval_seconds=0.15
    )
    assert len(sock.sent) == 1  # second splash within the window is dropped

    await asyncio.sleep(0.2)
    await mgr.broadcast_position(
        {"mmsi": 1, "lat": 19.2}, key="mmsi-1", interval_seconds=0.15
    )
    assert len(sock.sent) == 2  # window elapsed -> delivered

    # Different vessels are throttled independently.
    await mgr.broadcast_position(
        {"mmsi": 2, "lat": 20.0}, key="mmsi-2", interval_seconds=0.15
    )
    assert len(sock.sent) == 3
async def test_start_heartbeat_runs_a_single_shared_task() -> None:
    mgr = ConnectionManager()
    mgr.start_heartbeat()
    first_task = mgr._heartbeat_task
    assert first_task is not None and not first_task.done()
    mgr.start_heartbeat()
    mgr.start_heartbeat()
    assert mgr._heartbeat_task is first_task  # idempotent
    mgr.stop_heartbeat()
    with suppress(asyncio.CancelledError):
        await asyncio.sleep(0)
    assert mgr._heartbeat_task is None


async def test_heartbeat_pings_live_sockets_and_prunes_dead_ones() -> None:
    mgr = ConnectionManager()
    live, dead = FakeSocket(), FakeSocket(fail_after=1)
    await mgr.connect(live)
    await mgr.connect(dead)
    live.sent.clear()

    task = asyncio.create_task(mgr.heartbeat(interval_seconds=0.05))
    await asyncio.sleep(0.15)

    assert dead not in mgr.active_connections
    assert live in mgr.active_connections
    assert live.sent  # received at least one heartbeat ping
    assert all(message == {"event": "ping", "payload": {}} for message in live.sent)

    task.cancel()
    await task  # heartbeat swallows CancelledError and returns


# ---------------------------------------------------------------------------
# endpoint tests (the real /ws/live router through TestClient)
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _ws_key(monkeypatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", SECRET)


@pytest.fixture(autouse=True)
def _clean_global_manager() -> None:
    """Never leak sockets / heartbeat tasks across endpoint tests."""
    yield
    manager.stop_heartbeat()
    for sock in list(manager.active_connections):
        manager.disconnect(sock)


@pytest.fixture
def app() -> FastAPI:
    """Bare app with only the live WS router mounted (no DB / lifespan)."""
    from app.routers import ws as ws_router

    test_app = FastAPI()
    test_app.include_router(ws_router.router)
    return test_app


def _connect(client: TestClient, token: str):
    return client.websocket_connect(f"{URL}?token={token}")
def test_missing_token_rejected(app: FastAPI) -> None:
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc, client.websocket_connect(URL):
            pass
        assert exc.value.code == 1008


def test_invalid_token_rejected(app: FastAPI) -> None:
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc, _connect(
            client, "definitely-not-a-jwt"
        ):
            pass
        assert exc.value.code == 1008


def test_expired_token_rejected(app: FastAPI) -> None:
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as exc, _connect(
            client, _make_token(expired=True)
        ):
            pass
        assert exc.value.code == 1008


def test_valid_token_receives_connected_ack(app: FastAPI) -> None:
    with TestClient(app) as client, _connect(client, _make_token()) as ws:
        msg = ws.receive_json()
        assert msg["event"] == EVENT_CONNECTED
        assert "id" in msg["payload"]


def test_alert_broadcast_delivered_to_client(app: FastAPI) -> None:
    payload = _alert_payload()
    with TestClient(app) as client, _connect(client, _make_token()) as ws:
        assert ws.receive_json()["event"] == EVENT_CONNECTED
        # Drive the broadcast on the app's own event loop, exactly as a
        # producer would (e.g. Task 4.1 after inserting an alert row).
        client.portal.call(publish_alert, payload)
        msg = ws.receive_json()
        assert msg == {"event": EVENT_ALERT, "payload": payload}


def test_alert_broadcast_delivered_to_all_clients(app: FastAPI) -> None:
    payload = _alert_payload()
    with TestClient(app) as client, _connect(client, _make_token()) as ws1:
        assert ws1.receive_json()["event"] == EVENT_CONNECTED
        with _connect(client, _make_token()) as ws2:
            assert ws2.receive_json()["event"] == EVENT_CONNECTED
            client.portal.call(publish_alert, payload)
            assert ws1.receive_json()["event"] == EVENT_ALERT
            assert ws2.receive_json()["event"] == EVENT_ALERT


def test_anomaly_event_delivered_to_client(app: FastAPI) -> None:
    payload = {
        "id": 12,
        "mmsi": 419000001,
        "anomaly_type": "sudden_stop",
        "severity": "high",
        "lat": 19.05,
        "lon": 72.85,
        "detected_at": "2026-08-10T06:00:00Z",
        "status": "open",
    }
    with TestClient(app) as client, _connect(client, _make_token()) as ws:
        assert ws.receive_json()["event"] == EVENT_CONNECTED
        client.portal.call(publish_anomaly, payload)
        msg = ws.receive_json()
        assert msg == {"event": EVENT_ANOMALY, "payload": payload}


def test_position_event_delivered_to_client(app: FastAPI) -> None:
    payload = {"mmsi": 419000001, "lat": 19.05, "lon": 72.85, "speed": 8.2}
    with TestClient(app) as client, _connect(client, _make_token()) as ws:
        assert ws.receive_json()["event"] == EVENT_CONNECTED
        client.portal.call(partial(publish_position, payload, key="419000001"))
        msg = ws.receive_json()
        assert msg["event"] == "position"
        assert msg["payload"] == payload


def test_disconnect_unregisters_socket(app: FastAPI) -> None:
    with TestClient(app) as client:
        with _connect(client, _make_token()) as ws:
            assert ws.receive_json()["event"] == EVENT_CONNECTED
            assert manager.connection_count >= 1
        # Context exit = clean WebSocketDisconnect handled server-side.
        assert manager.connection_count == 0