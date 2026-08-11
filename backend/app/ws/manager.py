"""In-memory WebSocket connection manager (Task 6.1).

Owns the liveness of every dashboard WebSocket and the delivery of real-time
events. One shared instance lives at ``routers/ws.py`` and is the integration
point for every background producer (anomaly engine today, Task 4.1 alert
generation next).

Event names (contract with the frontend ``/ws/live`` client, Task 6.2):

* ``connected`` — ack sent to a brand-new socket right after ``accept()``.
* ``alert``     — ``{"event": "alert", "payload": {alert_id, mmsi, vessel_name,
                  severity, confidence, lat, lon, anomaly_type, created_at}}``.
* ``anomaly``   — ``{"event": "anomaly", "payload": {id, mmsi, anomaly_type,
                  severity, description, lat, lon, detected_at, status}}``.
* ``position``  — ``{"event": "position", "payload": {mmsi, lat, lon, speed,
                  course, recorded_at}}`` (throttled, 1/s per vessel).
* ``ping``      — heartbeat sent to every live socket every 30s.

Design points:

* ``broadcast()`` is fully concurrent (``asyncio.gather``) so one slow or
  wedged client never stalls the others, and per-socket failures only remove
  that socket.
* The 30s heartbeat is a **single shared task** (not one per connection) which
  pings every client and drops the dead ones, so memory never grows
  unboundedly.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import WebSocket

# Event names — keep in sync with the frontend WebSocket client (Task 6.2).
EVENT_ALERT = "alert"
EVENT_ANOMALY = "anomaly"
EVENT_POSITION = "position"
EVENT_PING = "ping"
EVENT_CONNECTED = "connected"

# Max position splashes per vessel per second (map flood guard).
POSITION_THROTTLE_SECONDS = 1.0
# Heartbeat cadence; sockets that fail a ping are pruned.
HEARTBEAT_INTERVAL_SECONDS = 30.0


def event_message(event: str, payload: Any) -> dict[str, Any]:
    """Wrap ``payload`` in the ``{"event": ..., "payload": ...}`` envelope."""
    return {"event": event, "payload": payload}


class ConnectionManager:
    """Bookkeeping + fan-out for the live dashboard sockets."""

    def __init__(self) -> None:
        self.active_connections: set[WebSocket] = set()
        self._position_last_sent: dict[str, float] = {}
        self._heartbeat_task: asyncio.Task[None] | None = None

    # ------------------------------------------------------------------ state
    @property
    def connection_count(self) -> int:
        """Number of live sockets (exposed for monitoring / tests)."""
        return len(self.active_connections)

    async def connect(self, websocket: WebSocket) -> None:
        """Accept a validated socket, register it, ack it, ensure heartbeat."""
        await websocket.accept()
        self.active_connections.add(websocket)
        await self.send(websocket, event_message(EVENT_CONNECTED, {"id": id(websocket)}))
        self.start_heartbeat()

    def disconnect(self, websocket: WebSocket) -> None:
        """Unregister a socket (idempotent, safe to call from any path)."""
        self.active_connections.discard(websocket)

    # ------------------------------------------------------------------ send
    async def send(self, websocket: WebSocket, message: dict[str, Any]) -> None:
        """Send one JSON dict to a single socket."""
        await websocket.send_json(message)

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Fan one message out to every live socket, concurrently.

        A socket whose ``send_json`` raises (client vanished / connection lost)
        is removed from the set so it stops receiving and stops inflating
        memory; every other client still gets the event.
        """
        if not self.active_connections:
            return

        connections = list(self.active_connections)
        results = await asyncio.gather(
            *(self.send(websocket, message) for websocket in connections),
            return_exceptions=True,
        )
        for websocket, result in zip(connections, results):
            if isinstance(result, Exception):
                self.disconnect(websocket)

    async def broadcast_alert(self, payload: dict[str, Any]) -> None:
        """Push an ``alert`` event (Task 4.1 alert-creation integration point)."""
        await self.broadcast(event_message(EVENT_ALERT, payload))

    async def broadcast_anomaly(self, payload: dict[str, Any]) -> None:
        """Push an ``anomaly`` event (live detection feed)."""
        await self.broadcast(event_message(EVENT_ANOMALY, payload))

    async def broadcast_position(
        self,
        payload: dict[str, Any],
        *,
        key: str,
        interval_seconds: float = POSITION_THROTTLE_SECONDS,
    ) -> None:
        """Push a ``position`` event at most once per ``key`` per interval.

        ``key`` should be the MMSI so a chatty vessel cannot flood the map.
        Uses ``time.monotonic()`` so it is immune to wall-clock jumps.
        """
        now = time.monotonic()
        last_sent = self._position_last_sent.get(key, 0.0)
        if now - last_sent < interval_seconds:
            return
        self._position_last_sent[key] = now
        await self.broadcast(event_message(EVENT_POSITION, payload))


    # -------------------------------------------------------------- heartbeat
    def start_heartbeat(
        self, interval_seconds: float = HEARTBEAT_INTERVAL_SECONDS
    ) -> None:
        """Ensure exactly one shared heartbeat task is running.

        Idempotent: extra calls while a heartbeat is alive are no-ops, so N
        connected clients never spawn N redundant broadcast loops.
        """
        task = self._heartbeat_task
        if task is not None and not task.done():
            return
        self._heartbeat_task = asyncio.create_task(
            self.heartbeat(interval_seconds), name="ws-heartbeat"
        )

    def stop_heartbeat(self) -> None:
        """Cancel the shared heartbeat (used on shutdown / in tests)."""
        task = self._heartbeat_task
        self._heartbeat_task = None
        if task is not None and not task.done():
            task.cancel()

    async def heartbeat(
        self, interval_seconds: float = HEARTBEAT_INTERVAL_SECONDS
    ) -> None:
        """Ping every live socket on a cadence; dead ones are pruned.

        Runs until cancelled. A cancelled task unwinds here without error.
        """
        try:
            while True:
                await asyncio.sleep(interval_seconds)
                # Pinging every socket doubles as liveness pruning: sockets whose
                # send fails are disconnected by ``broadcast()``.
                if self.active_connections:
                    await self.broadcast(event_message(EVENT_PING, {}))
        except asyncio.CancelledError:
            # Swallow so stop_heartbeat() teardown stays silent.
            return