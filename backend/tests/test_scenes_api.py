"""Tests for the local Sentinel-1 scene catalog API.

The router is mounted on a bare FastAPI app (no DB / lifespan) and pointed at
the real ``gis/scenes/`` cache produced by the pre-download job. Data-driven
assertions hold whenever at least one scene is cached.
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.security import create_token
from app.routers import scenes

app = FastAPI()
app.include_router(scenes.router)
client = TestClient(app)


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {create_token('operator')}"}


def _get(path: str):
    return client.get(path, headers=_auth())


def _cached_ids() -> list[str]:
    return [entry["id"] for entry in _get("/api/scenes").json()["scenes"]]


def test_list_scenes_shape():
    payload = _get("/api/scenes").json()
    assert "count" in payload and "scenes" in payload
    assert payload["count"] == len(payload["scenes"])
    for entry in payload["scenes"]:
        assert {"id", "title", "acquisition_time", "footprint", "files"} <= entry.keys()
        assert entry["footprint"]["type"] in {"Polygon", "MultiPolygon"}


def test_scene_detail_and_subresources():
    ids = _cached_ids()
    if not ids:
        return
    scene_id = ids[0]
    assert _get(f"/api/scenes/{scene_id}").status_code == 200
    footprint = _get(f"/api/scenes/{scene_id}/footprint")
    assert footprint.status_code == 200
    assert footprint.json()["type"] in {"Polygon", "MultiPolygon"}
    preview = _get(f"/api/scenes/{scene_id}/preview.png")
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/png"
    assert preview.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_measurement_stats_when_cached():
    entries = _get("/api/scenes").json()["scenes"]
    with_measurement = [e["id"] for e in entries if e["has_measurement"]]
    if not with_measurement:
        return
    stats = _get(f"/api/scenes/{with_measurement[0]}/stats").json()
    assert stats["width"] > 0 and stats["height"] > 0
    assert stats["finite_pct"] > 0


def test_unknown_scene_404():
    assert _get("/api/scenes/does-not-exist").status_code == 404
    assert _get("/api/scenes/../.env").status_code == 404