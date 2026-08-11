"""EUMETSAT ocean conditions client.

Provides coarse (~2-4 km) quasi-live conditions layers over the Indian Ocean
via the EUMETSAT Data Store. Refreshed every 15 min as an always-fresh
backdrop for the operations map.

Design rules (mirror gis/gibs_client.py):
* Thin client - only httpx required.
* Injectable httpx.Client so the client is fully unit-testable offline.
* Returns None gracefully when the API key is missing or the request
  fails (never raises on the happy-path caller).
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

import httpx

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger("gis.eumetsat_client")

EUMETSAT_DATA_STORE_BASE = "https://api.eumetsat.eu/data/store"
DEFAULT_COLLECTION_ID = "EO:EUMETSAT:MET:OCEAN:INDIAN_OCEAN:15MIN:2KM"
DEFAULT_BBOX = (40.0, -40.0, 120.0, 30.0)


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return default


class EumetsatClient:
    """Thin client for the EUMETSAT Data Store REST API."""

    def __init__(
        self,
        api_key: str | None = None,
        collection_id: str | None = None,
        http_client: Any = None,
    ) -> None:
        self.api_key = api_key or _env("EUMETSAT_API_KEY", "")
        self.collection_id = collection_id or _env(
            "EUMETSAT_COLLECTION_ID", DEFAULT_COLLECTION_ID
        )
        self._http_client = http_client

    def _client(self) -> httpx.Client:
        if self._http_client is not None:
            return self._http_client
        headers: dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return httpx.Client(
            base_url=EUMETSAT_DATA_STORE_BASE,
            headers=headers,
            timeout=30.0,
        )

    def _request(
        self, path: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any] | None:
        """Make a GET request and return JSON, or None on failure."""
        if not self.api_key:
            logger.warning("EUMETSAT_API_KEY not set; returning None.")
            return None
        try:
            with self._client() as client:
                resp = client.get(path, params=params)
                if resp.status_code == 200:
                    return resp.json()
                logger.warning(
                    "EUMETSAT %s -> HTTP %s: %s",
                    path,
                    resp.status_code,
                    resp.text[:300],
                )
        except Exception as exc:
            logger.warning("EUMETSAT request failed for %s: %s", path, exc)
        return None

    def latest_conditions(
        self,
        bbox: tuple[float, float, float, float] | None = None,
        when: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Return the latest ocean conditions summary for bbox."""
        if not self.api_key:
            return None

        bbox = bbox or DEFAULT_BBOX
        when = when or datetime.now(timezone.utc)
        west, south, east, north = bbox

        search_params: dict[str, Any] = {
            "bbox": f"{west},{south},{east},{north}",
            "sort": "-publicationDate",
            "limit": 1,
        }
        data = self._request(
            f"/collections/{self.collection_id}/items",
            params=search_params,
        )
        if data is None:
            return None

        features: list[dict[str, Any]] = data.get("features", []) or []
        if not features:
            return None

        item = features[0]
        properties = item.get("properties", {}) or {}
        assets = item.get("assets", {}) or {}

        image_url: str | None = None
        content_type: str | None = None
        for key in ("image", "tile", "data", "thumbnail", "preview"):
            asset = assets.get(key)
            if isinstance(asset, dict):
                image_url = asset.get("href") or asset.get("url")
                content_type = asset.get("type", "")
                if image_url:
                    break

        if not image_url:
            for key, asset in assets.items():
                if isinstance(asset, dict):
                    ct = str(asset.get("type", ""))
                    if any(
                        tag in ct
                        for tag in ("image", "tiff", "jpeg", "png", "geotiff")
                    ):
                        image_url = asset.get("href") or asset.get("url")
                        content_type = ct
                        break

        if not image_url:
            return None

        pub_str = (
            properties.get("publicationDate")
            or properties.get("datetime")
            or ""
        )
        freshness_hours: float | None = None
        if pub_str:
            try:
                pub_dt = datetime.fromisoformat(pub_str.replace("Z", "+00:00"))
                freshness_hours = max(
                    0.0, (when - pub_dt).total_seconds() / 3600.0
                )
            except (ValueError, TypeError):
                pass

        return {
            "source": "eumetsat",
            "provider": "EUMETSAT Data Store",
            "collection": self.collection_id,
            "item_id": item.get("id"),
            "date": pub_str[:10] if pub_str else None,
            "publication_date": pub_str,
            "freshness_hours": (
                round(freshness_hours, 1)
                if freshness_hours is not None
                else None
            ),
            "bbox": list(bbox),
            "center": {
                "lat": (south + north) / 2.0,
                "lon": (west + east) / 2.0,
            },
            "image_url": image_url,
            "content_type": content_type,
            "properties": properties,
        }
