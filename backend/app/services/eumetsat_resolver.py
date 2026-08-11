"""EUMETSAT conditions freshness resolver.

Decides whether a fresh EUMETSAT ocean-conditions layer is available for the
requested bounding box and returns a structured payload the frontend can use
as an always-fresh backdrop.

The client is injected for tests; the default path lazily constructs the real
client so this module imports without network or a live DB.
"""
from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.config import settings  # noqa: E402

logger = logging.getLogger("app.services.eumetsat_resolver")


def parse_when(value: str | None) -> datetime | None:
    """Parse an ISO-8601 string into a tz-aware datetime (or None)."""
    if not value:
        return None
    raw = value.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def default_bbox() -> tuple[float, float, float, float]:
    """Return the demo bbox (west, south, east, north) from AIS config."""
    s, w, n, e = (float(x) for x in settings.ais_bbox.split(","))
    return (w, s, e, n)


def resolve_eumetsat_conditions(
    when: datetime | None = None,
    *,
    bbox: tuple[float, float, float, float] | None = None,
    eumetsat_client: Any = None,
) -> dict[str, Any]:
    """Return the latest EUMETSAT conditions for ``bbox``.

    Returns ``available: False`` when the API key is missing, the client
    returns no data, or the request errors — never raises.
    """
    when = when or datetime.now(timezone.utc)
    bbox = bbox or default_bbox()
    try:
        if eumetsat_client is None:
            from gis.eumetsat_client import EumetsatClient

            eumetsat_client = EumetsatClient()
        result = eumetsat_client.latest_conditions(bbox=bbox, when=when)
        if result is not None:
            result["available"] = True
            result.setdefault("bbox", list(bbox))
            return result
    except Exception as exc:  # noqa: BLE001 - EUMETSAT failure must not kill the API
        logger.warning("EUMETSAT conditions lookup failed: %s", exc)

    return {
        "source": "eumetsat",
        "provider": "EUMETSAT Data Store",
        "available": False,
        "bbox": list(bbox),
        "note": "EUMETSAT conditions unavailable (missing API key or no data).",
    }
