"""Live WebSocket channel (Task 6.1) — the "alert just fired" push.

Exposes ``GET /ws/live?token=<jwt>`` which the dashboard (Task 6.2) opens with
the JWT in the **query string** (browsers cannot set headers on a WebSocket
handshake). After auth the socket is registered with the shared
:class:`~app.ws.manager.ConnectionManager` and receives every event it
broadcasts.

Event schema (contract with the frontend — do not change without the
frontend team):

* ``connected`` — ack right after ``accept()``, payload ``{"id": <sock id>}``.
* ``alert`` — the toast/sound event Task 4.1 generates on a new alert::

      {"event": "alert", "payload": {
          "alert_id": 7, "mmsi": 419000001, "vessel_name": "MT FALCON",
          "severity": "high", "confidence": 0.93, "lat": 19.05, "lon": 72.85,
          "anomaly_type": "sudden_stop", "created_at": "2026-08-10T06:00:00Z"}}

* ``anomaly`` — a raw detection hit, broadcast by the engine the instant an
  ``anomalies`` row is persisted.
* ``position`` — throttled live-map splash (1/s per vessel).
* ``ping`` — 30s heartbeat used for dead-connection pruning.

The ``publish_*`` functions at the bottom are the integration points Task 4.1's
alert generation should call.
"""
from __future__ import annotations

import os
from typing import Any

import jwt
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..ws.manager import ConnectionManager

router = APIRouter(tags=["websocket"])

# One shared manager for every connected browser and every publisher in the app.
manager = ConnectionManager()


# -------------------------------------------------------------------- JWT auth
def _jwt_secret() -> str:
    """JWT signing/validation secret.

    Resolution order: ``JWT_SECRET_KEY`` env (explicit ws secret) then
    ``SECRET_KEY`` env (the app-wide secret from ``.env``, see
    ``.env.example``). Empty when neither is configured — validated connections
    are then impossible until an operator sets one, which is the safe default.
    """
    return os.getenv("JWT_SECRET_KEY") or os.getenv("SECRET_KEY") or ""


def _jwt_algorithm() -> str:
    return os.getenv("JWT_ALGORITHM", "HS256")


def validate_token(token: str) -> dict[str, Any]:
    """Validate a JWT supplied through the WebSocket query parameter.

    Raises :class:`ValueError` when no secret is configured and
    :class:`jwt.InvalidTokenError` for a missing/bad/expired token.
    """
    secret = _jwt_secret()
    if not secret:
        raise ValueError("JWT secret is not configured")
    return jwt.decode(token, secret, algorithms=[_jwt_algorithm()])


# ----------------------------------------------------------- event publishers
# Task 4.1 / AIS ingestor integration points: calling these from anywhere in
# the app pushes the event to every live dashboard in <1s.
async def publish_alert(payload: dict[str, Any]) -> None:
    """Push an ``alert`` event — Task 4.1 calls this when an alert row is made."""
    await manager.broadcast_alert(payload)


async def publish_anomaly(payload: dict[str, Any]) -> None:
    """Push an ``anomaly`` event — called by the detection engine."""
    await manager.broadcast_anomaly(payload)


async def publish_position(payload: dict[str, Any], *, key: str) -> None:
    """Push a throttled ``position`` event (throttle key = MMSI)."""
    await manager.broadcast_position(payload, key=key)


# --------------------------------------------------------------- /ws/live endpoint
@router.websocket("/ws/live")
async def websocket_live(websocket: WebSocket) -> None:
    """Live dashboard channel, authenticated by ``?token=<jwt>``.

    Rejects with WebSocket close code 1008 (policy violation) when the token is
    missing, invalid, expired or the JWT secret is unconfigured.
    """
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=1008, reason="Missing token")
        return

    try:
        validate_token(token)
    except (jwt.InvalidTokenError, ValueError):
        await websocket.close(code=1008, reason="Invalid token")
        return

    # From here on the socket is live for the whole dashboard session.
    await manager.connect(websocket)

    try:
        # Client -> server messages are not part of the 6.1 contract; consuming
        # keeps us aware of a clean disconnect so the socket is unregistered.
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass  # clean client departure
    finally:
        # Free the socket on every exit path (clean disconnect, network drop,
        # worker shutdown), or dead browsers would pile up in the manager.
        manager.disconnect(websocket)