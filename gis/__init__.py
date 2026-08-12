"""Copernicus/Sentinel-1 + NASA GIBS + Open-Meteo/CMEMS integration package (GIS layer)."""
from .cmems_client import CmemsClient
from .gibs_client import (
    GIBSTileClient,
    GibsSettings,
    build_tile_url,
    tile_for_lonlat,
    tiles_for_bbox,
)
from .openmeteo_client import (
    DEFAULT_MARINE_VARS,
    DEFAULT_WIND_VARS,
    OpenMeteoClient,
    wind_vector,
)
from .sentinel_client import (
    CdseSettings,
    CdseToken,
    CdseTokenManager,
    S1Scene,
    SearchResult,
    SentinelClient,
    TokenError,
    scenes_dir,
)

__all__ = [
    "CdseSettings",
    "CdseToken",
    "CdseTokenManager",
    "S1Scene",
    "SearchResult",
    "SentinelClient",
    "TokenError",
    "scenes_dir",
    "GIBSTileClient",
    "GibsSettings",
    "build_tile_url",
    "tile_for_lonlat",
    "tiles_for_bbox",
    "OpenMeteoClient",
    "DEFAULT_WIND_VARS",
    "DEFAULT_MARINE_VARS",
    "wind_vector",
    "CmemsClient",
]