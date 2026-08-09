"""EOSDIS / NASA GIBS (Global Imagery Browse Services) WMTS client.

GIBS is a free, keyless (for these layers) source of **global daily optical
browse imagery**. It is used by Oil Spill Guardian as a *freshness fallback*:
when the primary CDSE Sentinel-1 pass is absent, too old, or not yet published,
GIBS still gives us a true-color picture of the area that is at most ~3-5 h old.

Everything lives free of heavy GIS dependencies (only ``httpx``): given a region
bounding box we work out the EPSG:4326 WMTS tile grid, probe candidate days for
the newest available browse tile, and emit the tile URLs the frontend map can
load directly.

Endpoints
---------
* WMTS (EPSG:4326, ``best`` variant):
  ``https://gibs.earthdata.nasa.gov/wmts/epsg4326/best/{layer}/default/{DATE}/250m/{TileMatrix}/{TileRow}/{TileCol}.jpeg``

Design rules (mirror ``gis/sentinel_client.py``):
* Browse tiles only - never full-resolution optical; this is a visual/context
  source, not the analysis path (which stays Sentinel-1 SAR on CDSE).
* Injectable ``httpx.Client`` so the client is fully unit-testable offline
  (see ``gis/tests/test_gibs_client.py``).
* Optional Earthdata Login (EDL) token passed through ``?token=`` when set in
  the environment (``GIBS_TOKEN``) - never required for the defaults.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional at runtime
    pass

logger = logging.getLogger("gis.gibs_client")

# ---------------------------------------------------------------------------
# Defaults / endpoints
# ---------------------------------------------------------------------------
GIBS_BASE = "https://gibs.earthdata.nasa.gov/wmts/epsg4326/best"
TILE_SIZE = 256

# True-color corrected-reflectance browse layers, in order of preference.
# Terra (mid-morning) first; MODIS/VIIRS daily composites cover Mumbai daily.
DEFAULT_LAYERS = (
    "MODIS_Terra_CorrectedReflectance_TrueColor",
    "VIIRS_SNPP_CorrectedReflectance_TrueColor",
    "VIIRS_NOAA20_CorrectedReflectance_TrueColor",
    "MODIS_Aqua_CorrectedReflectance_TrueColor",
)

# GIBS EPSG:4326 250m tile-matrix set. These are the real MatrixWidth/MatrixHeight
# values for each TileMatrix level (0-8) from the GIBS GetCapabilities document.
DEFAULT_TILE_MATRIX_SET = "250m"
DEFAULT_TILE_EXT = ".jpeg"

# Level 8 gives ~1.1 deg/tile (320x160 global tiles), a good fit for a regional view.
DEFAULT_ZOOM = 8

# How many days back to look for the newest available browse tile (~3 h latency
# plus a safety margin for gaps / cloud).
DEFAULT_LOOKBACK_DAYS = 7

# GIBS EPSG:4326 full extent (degrees).
WEST, SOUTH, EAST, NORTH = -180.0, -90.0, 180.0, 90.0

# Real GIBS 250m TileMatrix dimensions (MatrixWidth, MatrixHeight).
_TILE_MATRIX: dict[int, tuple[int, int]] = {
    0: (2, 1),
    1: (3, 2),
    2: (5, 3),
    3: (10, 5),
    4: (20, 10),
    5: (40, 20),
    6: (80, 40),
    7: (160, 80),
    8: (320, 160),
}


def _clamp_zoom(zoom: int) -> int:
    return max(0, min(zoom, max(_TILE_MATRIX.keys())))


def _matrix_dims(zoom: int) -> tuple[int, int]:
    z = _clamp_zoom(zoom)
    return _TILE_MATRIX[z]


# ---------------------------------------------------------------------------
# env helpers (no pydantic dependency in the gis package)
# ---------------------------------------------------------------------------
def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class GibsSettings:
    base: str = field(default_factory=lambda: _env("GIBS_BASE", default=GIBS_BASE))
    layers: tuple[str, ...] = field(default=DEFAULT_LAYERS)
    zoom: int = field(default_factory=lambda: _env_int("GIBS_ZOOM", DEFAULT_ZOOM))
    lookback_days: int = field(default_factory=lambda: _env_int("GIBS_LOOKBACK_DAYS", DEFAULT_LOOKBACK_DAYS))
    token: str = field(default_factory=lambda: _env("GIBS_TOKEN", default=""))

    def __post_init__(self) -> None:
        if not self.layers:
            raise ValueError("GIBS layers must not be empty")


# ---------------------------------------------------------------------------
# URL / grid math (pure functions, no network)
# ---------------------------------------------------------------------------
def build_tile_url(
    base: str,
    layer: str,
    when: date,
    col: int,
    row: int,
    zoom: int | None = None,
    token: str | None = None,
) -> str:
    """Build a GIBS WMTS tile URL using the real template.

    The template matches the ``ResourceURL`` advertised by GIBS
    ``WMTSCapabilities.xml`` for the corrected-reflectance true-color layers:

        ``{base}/{layer}/default/{DATE}/250m/{TileMatrix}/{TileRow}/{TileCol}.jpeg``
    """
    z = _clamp_zoom(zoom if zoom is not None else DEFAULT_ZOOM)
    url = f"{base}/{layer}/default/{when.isoformat()}/250m/{z}/{row}/{col}.jpeg"
    if token:
        url = f"{url}?token={token}"
    return url


def tile_for_lonlat(lon: float, lat: float, zoom: int) -> tuple[int, int]:
    """Return the ``(col, row)`` GIBS EPSG:4326 tile covering (lon, lat)."""
    ncol, nrow = _matrix_dims(zoom)
    col = int((lon + 180.0) / 360.0 * ncol)
    row = int((90.0 - lat) / 180.0 * nrow)
    col = max(0, min(col, ncol - 1))
    row = max(0, min(row, nrow - 1))
    return col, row


def tiles_for_bbox(bbox: tuple[float, float, float, float], zoom: int) -> list[tuple[int, int]]:
    """Return every ``(col, row)`` tile that intersects the bbox."""
    ncol, nrow = _matrix_dims(zoom)
    west, south, east, north = bbox
    col_west, row_north = tile_for_lonlat(west, north, zoom)
    col_east, row_south = tile_for_lonlat(east, south, zoom)
    return [
        (col, row)
        for row in range(row_north, row_south + 1)
        for col in range(col_west, col_east + 1)
    ]


def _ncols(zoom: int) -> int:
    return _matrix_dims(zoom)[0]


def _nrows(zoom: int) -> int:
    return _matrix_dims(zoom)[1]


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------
class GIBSTileClient:
    """Discovers and fetches the newest available GIBS true-color browse tile.

    Usage::

        client = GIBSTileClient()
        info = client.latest_imagery(bbox=(68.0, 17.0, 76.0, 23.0))
        print(info["date"], info["image_urls"][0])
    """

    def __init__(
        self,
        settings: GibsSettings | None = None,
        *,
        http: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or GibsSettings()
        self._http = http

    def _client(self) -> httpx.Client:
        if self._http is not None:
            return self._http
        return httpx.Client(timeout=30, follow_redirects=True)

    def tile_url(
        self, layer: str, when: date, col: int, row: int, zoom: int | None = None
    ) -> str:
        return build_tile_url(
            self.settings.base,
            layer,
            when,
            col,
            row,
            zoom=zoom,
            token=self.settings.token or None,
        )

    def probe_tile(
        self, layer: str, when: date, col: int, row: int, zoom: int | None = None
    ) -> httpx.Response | None:
        """GET a tile without raising; returns the response or ``None`` on failure."""
        url = self.tile_url(layer, when, col, row, zoom)
        try:
            resp = self._client().get(url)
            return resp
        except Exception:
            return None

    def has_tile(
        self, layer: str, when: date, col: int, row: int, zoom: int | None = None
    ) -> bool:
        """Return ``True`` if the tile exists (HTTP 200)."""
        resp = self.probe_tile(layer, when, col, row, zoom)
        return resp is not None and resp.status_code == 200

    def latest_available(
        self,
        lon: float,
        lat: float,
        *,
        when: datetime | None = None,
        layers: tuple[str, ...] | None = None,
        lookback_days: int | None = None,
        zoom: int | None = None,
    ) -> dict[str, Any] | None:
        """Return ``{layer, date}`` for the newest browse tile over (lon, lat).

        Probes candidate dates from ``when`` backwards (respecting the ~3 h
        browse latency: today\'s tile may not be published yet) and, per date,
        tries each configured layer until one returns HTTP 200.
        """
        when = when or datetime.now(timezone.utc)
        zoom = zoom if zoom is not None else self.settings.zoom
        layers = layers or self.settings.layers
        days = lookback_days if lookback_days is not None else self.settings.lookback_days
        col, row = tile_for_lonlat(lon, lat, zoom)
        for offset in range(days + 1):
            candidate = (when - timedelta(days=offset)).date()
            for layer in layers:
                if not layer:
                    continue
                if self.has_tile(layer, candidate, col, row, zoom):
                    return {"layer": layer, "date": candidate}
        return None

    def fetch_tile(self, layer: str, when: date, col: int, row: int, zoom: int | None = None) -> dict[str, Any]:
        """Fetch a single tile\'s bytes/metadata (raises on HTTP error)."""
        url = self.tile_url(layer, when, col, row, zoom)
        resp = self._client().get(url)
        resp.raise_for_status()
        return {
            "url": url,
            "status": resp.status_code,
            "content_type": resp.headers.get("content-type"),
            "bytes": len(resp.content),
            "body": resp.content,
        }

    def latest_imagery(
        self,
        bbox: tuple[float, float, float, float],
        *,
        when: datetime | None = None,
        zoom: int | None = None,
    ) -> dict[str, Any] | None:
        """Return a structured summary + tile URLs for the newest imagery of ``bbox``.

        Returns ``None`` when no browse tile is currently available for the box.
        """
        when = when or datetime.now(timezone.utc)
        zoom = zoom if zoom is not None else self.settings.zoom
        west, south, east, north = bbox
        lon, lat = (west + east) / 2.0, (south + north) / 2.0

        found = self.latest_available(lon, lat, when=when, zoom=zoom)
        if not found:
            return None

        layer, day = found["layer"], found["date"]
        tiles = tiles_for_bbox((west, south, east, north), zoom)
        urls = [self.tile_url(layer, day, col, row, zoom) for col, row in tiles]

        # Freshness: treat each day\'s composite as centered at 12:00 UTC.
        rep = datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc)
        freshness = max(0.0, (when - rep).total_seconds() / 3600.0)

        return {
            "source": "gibs",
            "provider": "EOSDIS / NASA GIBS",
            "layer": layer,
            "date": day.isoformat(),
            "freshness_hours": round(freshness, 1),
            "bbox": [west, south, east, north],
            "center": {"lat": lat, "lon": lon},
            "zoom": zoom,
            "matrix": [_ncols(zoom), _nrows(zoom)],
            "tile_count": len(urls),
            "best": urls[0] if urls else None,
            "image_urls": urls,
        }
