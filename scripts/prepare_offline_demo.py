"""Prepare the offline demo:
- Ensure a local SAR scene cache exists under gis/scenes/.
- Pre-insert a sar_scenes + spill_detections row so fusion works offline.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

REPO_ROOT = Path(__file__).resolve().parents[1]
META_PATH = REPO_ROOT / "scripts" / "data" / "demo_meta.json"
SCENES_DIR = REPO_ROOT / "gis" / "scenes"


def _load_meta() -> dict:
    if not META_PATH.exists():
        return {}
    return json.loads(META_PATH.read_text(encoding="utf-8"))


def _write_scene_cache(scene_id: str, lat: float, lon: float, sensed_at: str) -> Path:
    SCENES_DIR.mkdir(parents=True, exist_ok=True)
    folder = SCENES_DIR / scene_id
    folder.mkdir(parents=True, exist_ok=True)

    # Minimal footprint polygon covering the anomaly point + 1km buffer.
    delta = 0.01
    footprint = {
        "type": "Polygon",
        "coordinates": [[
            [lon - delta, lat - delta],
            [lon + delta, lat - delta],
            [lon + delta, lat + delta],
            [lon - delta, lat + delta],
            [lon - delta, lat - delta],
        ]],
    }

    meta = {
        "id": scene_id,
        "title": f"Offline Demo Scene {scene_id}",
        "acquisition_time": sensed_at,
        "footprint": footprint,
        "files": [],
        "is_grdh": True,
        "is_iw": True,
        "is_cog": False,
        "platform": "S1A",
        "sensor": "IW",
        "polarizations": ["vv"],
        "s3_root": None,
        "thumbnail_url": None,
    }
    (folder / "scene.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    # 1x1 placeholder PNG so scenes router preview does not 404.
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00\x00\x02\x00\x01"
        b"\xe2!\xb3\xd6\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    (folder / "preview.png").write_bytes(png)

    index_path = SCENES_DIR / "index.json"
    index = {}
    if index_path.exists():
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            index = {}
    index[scene_id] = {"meta": str(folder / "scene.json")}
    index_path.write_text(json.dumps(index, indent=2), encoding="utf-8")

    return folder


async def _ensure_scene_and_spill(scene_id: str, lat: float, lon: float, sensed_at: str):
    _write_scene_cache(scene_id, lat, lon, sensed_at)
    print(f"[prepare_offline_demo] wrote scene cache {scene_id}")

    # Create tables if needed.
    from app.db.base import Base
    from app.db.models import SarScene, SpillDetection
    from app.db.session import engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Insert scene + spill if absent.
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.db.session import SessionLocal
    from geoalchemy2.elements import WKTElement

    delta = 0.01
    async with SessionLocal() as session:
        scene_row = await session.scalar(select(SarScene).where(SarScene.scene_id == scene_id))
        if scene_row is None:
            scene_footprint_wkt = f"POLYGON(({lon-delta:.3f} {lat-delta:.3f},{lon+delta:.3f} {lat-delta:.3f},{lon+delta:.3f} {lat+delta:.3f},{lon-delta:.3f} {lat+delta:.3f},{lon-delta:.3f} {lat-delta:.3f}))"
            scene_row = SarScene(
                scene_id=scene_id,
                platform="S1A",
                sensor="IW",
                footprint=WKTElement(scene_footprint_wkt, srid=4326),
                sensed_at=datetime.fromisoformat(sensed_at.replace("Z", "+00:00")).replace(tzinfo=None),
            )
            session.add(scene_row)
            await session.flush()
            print(f"[prepare_offline_demo] inserted sar_scenes id={scene_row.id}")
        else:
            print(f"[prepare_offline_demo] existing scene id={scene_row.id}")

        # Pre-seed a spill within 500m of the anomaly.
        spill_wkt = f"POLYGON(({lon-delta/2:.3f} {lat-delta/2:.3f},{lon+delta/2:.3f} {lat-delta/2:.3f},{lon+delta/2:.3f} {lat+delta/2:.3f},{lon-delta/2:.3f} {lat+delta/2:.3f},{lon-delta/2:.3f} {lat-delta/2:.3f}))"
        existing = await session.scalar(
            select(SpillDetection).where(SpillDetection.sar_scene_id == scene_row.id)
        )
        if existing is None:
            spill = SpillDetection(
                sar_scene_id=scene_row.id,
                source="sar",
                geometry=WKTElement(spill_wkt, srid=4326),
                confidence=0.9,
                area_m2=12500.0,
                status="pending",
            )
            session.add(spill)
            await session.flush()
            print(f"[prepare_offline_demo] inserted spill_detections id={spill.id}")
        else:
            print(f"[prepare_offline_demo] existing spill id={existing.id}")
        await session.commit()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scene-id", type=str, default="offline_demo_scene_01")
    args = parser.parse_args()

    meta = _load_meta()
    lat = float(meta.get("lat", 20.0))
    lon = float(meta.get("lon", 72.0))
    mmsi = int(meta.get("mmsi", 0))
    ts = meta.get("detected_at") or datetime.now(UTC).replace(tzinfo=None).isoformat().replace("+00:00", "Z")
    print(f"[prepare_offline_demo] meta mmsi={mmsi} lat={lat} lon={lon} ts={ts}")

    import asyncio
    asyncio.run(_ensure_scene_and_spill(args.scene_id, lat, lon, ts))


if __name__ == "__main__":
    main()
