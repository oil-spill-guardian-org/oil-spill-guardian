"""Imagery freshness resolver: CDSE Sentinel-1 first, GIBS true-color fallback.

This is the decision point behind Oil Spill Guardian's "always have a recent
picture" guarantee:

1. **CDSE (primary, analysis-grade SAR)** - a SENTINEL-1 GRD scene within
   ``imagery_recent_window_hours`` (default 48 h) is returned as-is. Sentinel-1
   revisit over a point is sparse (days), so this is frequently empty.
2. **GIBS (fallback, daily optical browse)** - whenever CDSE has no fresh scene
   (none found, too old, or the search errored), GIBS returns a true-color tile
   set that is at most ~3-5 h old. GIBS composites daily and covers Mumbai daily.
3. **None** - cleanly reports ``available: false`` when *every* source fails
   (never a 500 for the frontend).

The clients are injectable so the resolver is fully unit-testable offline
(see ``backend/tests/test_imagery_resolver.py``).
"""
from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.config import settings  # noqa: E402

logger = logging.getLogger("app.services.imagery_resolver")


def parse_when(value: str | None) -> datetime | None:
    """Parse an ISO-8601 string into a tz-aware ``datetime`` (or ``None``)."""
    if not value:
        return None
    raw = value.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def parse_bbox(raw: str | None) -> tuple[float, float, float, float] | None:
    """Parse ``west,south,east,north`` into a ``(w, s, e, n)`` tuple or ``None``."""
    if not raw:
        return None
    parts = [float(x) for x in raw.split(",")]
    if len(parts) != 4:
        raise ValueError("bbox must be 'west,south,east,north'")
    return (parts[0], parts[1], parts[2], parts[3])


def default_bbox() -> tuple[float, float, float, float]:
    """The app's demo region from ``AIS_BBOX`` (South,West,North,East in config)."""
    s, w, n, e = (float(x) for x in settings.ais_bbox.split(","))
    return (w, s, e, n)


def _bbox_center(bbox: tuple[float, float, float, float]) -> dict[str, float]:
    west, south, east, north = bbox
    return {"lat": (south + north) / 2.0, "lon": (west + east) / 2.0}


def resolve_current_imagery(
    when: datetime | None = None,
    *,
    bbox: tuple[float, float, float, float] | None = None,
    sentinel_client: Any = None,
    gibs_client: Any = None,
) -> dict[str, Any]:
    """Return the best currently-available imagery for ``bbox``.

    Order: fresh CDSE Sentinel scene -> GIBS daily true-color -> none.
    Clients are injected for tests; defaults construct the real ones lazily so
    this module imports without network or a live DB.
    """
    when = when or datetime.now(timezone.utc)
    bbox = bbox or default_bbox()
    center = _bbox_center(bbox)
    threshold_h = float(settings.imagery_recent_window_hours)

    # 1) CDSE first.
    scene_payload: dict[str, Any] | None = None
    try:
        if sentinel_client is None:
            from gis.sentinel_client import SentinelClient

            sentinel_client = SentinelClient()
        scene = sentinel_client.search_scene(
            lat=center["lat"], lon=center["lon"], when=when, lookback_hours=threshold_h
        )
        if scene is not None:
            age_h = abs((when - scene.acquisition_time).total_seconds()) / 3600.0
            if age_h <= threshold_h:
                scene_payload = scene.to_dict()
            else:
                logger.info(
                    "CDSE scene present but %.2fh old (threshold %.2fh); falling back to GIBS",
                    age_h,
                    threshold_h,
                )
    except Exception as exc:  # noqa: BLE001 - a CDSE failure must not kill the API
        logger.warning("CDSE imagery lookup failed: %s", exc)

    if scene_payload is not None:
        return {
            "source": "cdse",
            "provider": "Copernicus Data Space Ecosystem (CDSE)",
            "available": True,
            "center": center,
            "scene": scene_payload,
        }

    # 2) GIBS fallback.
    gibs_result: dict[str, Any] | None = None
    try:
        if gibs_client is None:
            from gis.gibs_client import GIBSTileClient

            gibs_client = GIBSTileClient()
        gibs_result = gibs_client.latest_imagery(bbox=bbox, when=when)
        if gibs_result is not None:
            gibs_result["center"] = center
            gibs_result["available"] = True
            return gibs_result
        logger.info("GIBS: no true-color browse tile available for %s", bbox)
    except Exception as exc:  # noqa: BLE001 - a GIBS failure must not kill the API
        logger.warning("GIBS imagery lookup failed: %s", exc)

    # 3) None.
    return {
        "source": "none",
        "provider": None,
        "available": False,
        "center": center,
        "note": "No recent CDSE Sentinel pass and no GIBS browse tile currently available.",
    }


def gibs_latest(
    when: datetime | None = None,
    *,
    bbox: tuple[float, float, float, float] | None = None,
    gibs_client: Any = None,
) -> dict[str, Any]:
    """GIBS-only availability (used by the ``/api/imagery/latest`` debugging route)."""
    when = when or datetime.now(timezone.utc)
    bbox = bbox or default_bbox()
    try:
        if gibs_client is None:
            from gis.gibs_client import GIBSTileClient

            gibs_client = GIBSTileClient()
        result = gibs_client.latest_imagery(bbox=bbox, when=when)
        if result is None:
            return {
                "source": "gibs",
                "provider": "EOSDIS / NASA GIBS",
                "available": False,
                "note": "No GIBS browse tile currently available for the box.",
            }
        result["center"] = _bbox_center(bbox)
        result["available"] = True
        return result
    except Exception as exc:  # noqa: BLE001
        logger.warning("GIBS lookup failed: %s", exc)
        return {
            "source": "gibs",
            "provider": "EOSDIS / NASA GIBS",
            "available": False,
            "note": f"GIBS lookup error: {exc}",
        }
