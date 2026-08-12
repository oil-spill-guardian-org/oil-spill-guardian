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
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[2]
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


# ---------------------------------------------------------------------------
# Hybrid imagery selection: SAR primary + NASA browse + EUMETSAT backdrop
# ---------------------------------------------------------------------------
def _iso_utc(dt: datetime | None) -> str | None:
    """ISO-8601 UTC string with a trailing ``Z`` (or ``None``)."""
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _age_hours(acq: datetime | None, when: datetime) -> float | None:
    """Non-negative hours between ``acq`` and ``when`` (rounded to 2 dp)."""
    if acq is None:
        return None
    return round(abs((when - acq).total_seconds()) / 3600.0, 2)


def _sar_image(scene: Any, when: datetime) -> dict[str, Any]:
    """Normalize a Sentinel-1 ``S1Scene`` into a hybrid ``sar_primary`` entry."""
    payload = scene.to_dict()
    acq = scene.acquisition_time
    return {
        "role": "sar_primary",
        "source": "cdse",
        "provider": "Copernicus Data Space Ecosystem (Sentinel-1 GRD)",
        "id": payload.get("id"),
        "title": payload.get("title"),
        "acquisition_time": _iso_utc(acq),
        "age_hours": _age_hours(acq, when),
        "footprint": payload.get("footprint") or {},
        "polarizations": payload.get("polarizations"),
        "is_cog": payload.get("is_cog"),
        "thumbnail_url": payload.get("thumbnail_url"),
        "s3_root": payload.get("s3_root"),
    }


def _gibs_image(result: dict[str, Any], when: datetime) -> dict[str, Any]:
    """Normalize a GIBS ``latest_imagery()`` payload into ``optical_context``."""
    day_str = result.get("date")
    acq: datetime | None = None
    if day_str:
        try:
            d = date.fromisoformat(str(day_str))
            acq = datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc)
        except ValueError:
            acq = parse_when(str(day_str))
    freshness = result.get("freshness_hours")
    if freshness is None:
        freshness = _age_hours(acq, when)
    return {
        "role": "optical_context",
        "source": result.get("source", "gibs"),
        "provider": result.get("provider", "EOSDIS / NASA GIBS"),
        "layer": result.get("layer"),
        "date": day_str,
        "acquisition_time": _iso_utc(acq) or day_str,
        "age_hours": round(float(freshness), 2) if freshness is not None else None,
        "image_urls": result.get("image_urls"),
        "best": result.get("best"),
    }


def _eumetsat_image(result: dict[str, Any], when: datetime) -> dict[str, Any]:
    """Normalize an EUMETSAT ``latest_conditions()`` payload into ``conditions_backdrop``."""
    acq = parse_when(result.get("publication_date"))
    freshness = result.get("freshness_hours")
    if freshness is None:
        freshness = _age_hours(acq, when)
    return {
        "role": "conditions_backdrop",
        "source": result.get("source", "eumetsat"),
        "provider": result.get("provider", "EUMETSAT Data Store"),
        "collection": result.get("collection"),
        "item_id": result.get("item_id"),
        "acquisition_time": result.get("publication_date") or result.get("date"),
        "age_hours": round(float(freshness), 2) if freshness is not None else None,
        "image_url": result.get("image_url"),
        "content_type": result.get("content_type"),
    }


# ---------------------------------------------------------------------------
# Hybrid imagery resolver: SAR primary + NASA browse + geostationary backdrop
# ---------------------------------------------------------------------------
def resolve_hybrid_imagery(
    when: datetime | None = None,
    *,
    bbox: tuple[float, float, float, float] | None = None,
    sentinel_client: Any = None,
    gibs_client: Any = None,
    eumetsat_client: Any = None,
) -> dict[str, Any]:
    """Build a composite imagery layer list for ``bbox``.

    Selection rules (see the task spec):

    * **CDSE Sentinel-1 SAR** (role ``sar_primary``) — the high-resolution radar
      that can reveal an actual slick.  Included *only* when a GRD/IW scene's
      acquisition time is within ``settings.sensor_recent_window_hours`` of
      ``when``.  Sentinel-1 revisit over a point is sparse (days), so this
      window is frequently exceeded.
    * **NASA GIBS browse** (role ``optical_context``) — VIIRS/MODIS daily
      true-color composite.  When a fresh SAR pass exists, GIBS rides
      **alongside** the SAR as a context layer.  When no fresh SAR pass exists,
      GIBS is the **sole** optical source.  Always requested; included only
      when a browse tile is available.
    * **EUMETSAT geostationary backdrop** (role ``conditions_backdrop``) — a
      15-min, ~2 km Meteosat Ocean & Sea-Ice product over the Indian Ocean.
      **Always** requested and included whenever a fresh frame exists, so the
      operations map always has a current backdrop even when both CDSE and
      GIBS are unavailable.

    Every returned image is normalized to ``acquisition_time`` (ISO-8601 UTC,
    trailing ``Z``) and ``age_hours`` (float hours since acquisition relative
    to ``when``).

    The response never 500s: each source is wrapped in its own
    ``try/except`` and degrades cleanly.  ``available`` is ``True`` when at
    least one layer resolved; ``images`` is the ordered list of successfully
    resolved layers.

    Clients are injected for testing; defaults construct the real ones lazily
    so this module imports without network access.
    """
    when = when or datetime.now(timezone.utc)
    bbox = bbox or default_bbox()
    center = _bbox_center(bbox)
    sar_window_h = float(settings.sensor_recent_window_hours)

    images: list[dict[str, Any]] = []
    sar_primary_available = False

    # 1) CDSE Sentinel-1 SAR — primary analysis layer when fresh.
    try:
        if sentinel_client is None:
            from gis.sentinel_client import SentinelClient

            sentinel_client = SentinelClient()
        scene = sentinel_client.search_scene(
            lat=center["lat"], lon=center["lon"], when=when, lookback_hours=sar_window_h
        )
        if scene is not None:
            age_h = abs((when - scene.acquisition_time).total_seconds()) / 3600.0
            if age_h <= sar_window_h:
                images.append(_sar_image(scene, when))
                sar_primary_available = True
            else:
                logger.info(
                    "CDSE scene present but %.2fh old (SAR window %.2fh); "
                    "skipping SAR primary layer",
                    age_h,
                    sar_window_h,
                )
    except Exception as exc:  # noqa: BLE001 - SAR failure must not kill the API
        logger.warning("CDSE SAR lookup failed: %s", exc)

    # 2) NASA GIBS browse — optical context (always included when available).
    try:
        if gibs_client is None:
            from gis.gibs_client import GIBSTileClient

            gibs_client = GIBSTileClient()
        gibs_result = gibs_client.latest_imagery(bbox=bbox, when=when)
        if gibs_result is not None:
            images.append(_gibs_image(gibs_result, when))
    except Exception as exc:  # noqa: BLE001 - GIBS failure must not kill the API
        logger.warning("GIBS lookup failed: %s", exc)

    # 3) EUMETSAT geostationary backdrop — always-on conditions layer.
    try:
        if eumetsat_client is None:
            from gis.eumetsat_client import EumetsatClient

            eumetsat_client = EumetsatClient()
        eumetsat_result = eumetsat_client.latest_conditions(bbox=bbox, when=when)
        if eumetsat_result is not None:
            images.append(_eumetsat_image(eumetsat_result, when))
    except Exception as exc:  # noqa: BLE001 - EUMETSAT failure must not kill the API
        logger.warning("EUMETSAT lookup failed: %s", exc)

    available = len(images) > 0
    return {
        "available": available,
        "bbox": [bbox[0], bbox[1], bbox[2], bbox[3]],
        "center": center,
        "sar_recent_window_hours": sar_window_h,
        "sar_primary_available": sar_primary_available,
        "image_count": len(images),
        "images": images,
    }
