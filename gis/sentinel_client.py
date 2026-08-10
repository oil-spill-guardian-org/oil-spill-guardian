"""Sentinel-1 / Copernicus Data Space Ecosystem (CDSE) client.

Owns all Copernicus integration for the Oil Spill Guardian demo:

* OAuth2 token helper (password-grant first, client-credentials fallback).
* Cached access tokens that auto-refresh before expiry.
* ``search_scene`` -> the nearest SENTINEL-1 GRD scene to a lat/lon/time.
* A local scene cache under ``gis/scenes/`` (pre-downloaded demo scenes).
* A fast on-demand read path straight from CDSE S3 (``rasterio.open("s3://...")``).

Design rule (demo): never let a live demo wait on a 1-2 GB SAFE download.
Scenes the demo needs are pre-downloaded by ``gis/prefetch_demo.py``; anything
that is *not* cached can be read directly from S3 with rasterio instead.

Endpoints
---------
* Token:   POST https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token
* STAC:    POST https://stac.dataspace.copernicus.eu/v1/search
* S3:      s3://eodata/Sentinel-1/GRD/... (rasterio / s3fs with CDSE S3 creds)

S3 direct-read path (documented)
-------------------------------
The STAC item carries the S3 root of the product, e.g.::

    s3://eodata/Sentinel-1/GRD/IW/DV/2024/01/15/S1A_IW_GRDH_1SDV_....SAFE/

The full-resolution amplitude image is ``<root>/measurement/s1a-iw-grd-vv-*.tiff``
(and ``-vh-*.tiff`` for dual-pol). Newer GRD products ship as Cloud-Optimized
GeoTIFFs (title ends ``_COG``) that rasterio can open over S3 with zero local
download:

    scene = client.search_scene(lat=20.0, lon=72.0, when=...)
    with scene.open_rasterio() as ds:      # streams from S3, no local copy
        array = ds.read(1)

Credentials for that S3 access live in ``CDSE_S3_ACCESS_KEY`` /
``CDSE_S3_SECRET_KEY`` (S3 tab of the CDSE dashboard). ``open_rasterio`` is
local-first: scenes pre-downloaded into ``gis/scenes/`` open from the local
measurement TIFF with zero network; only uncached scenes stream from S3.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Self

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional at runtime
    pass

import httpx

logger = logging.getLogger("gis.sentinel_client")

# ---------------------------------------------------------------------------
# Defaults / endpoints
# ---------------------------------------------------------------------------
TOKEN_URL = (
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
)
STAC_URL = "https://stac.dataspace.copernicus.eu/v1/search"
DEFAULT_LOOKBACK_HOURS = 72

# The legacy "SENTINEL-1" collection id is retired on CDSE; the current GRD
# collection is "sentinel-1-grd". We try the current one first and fall back
# to the legacy id for robustness.
DEFAULT_GRD_COLLECTIONS = ("sentinel-1-grd", "SENTINEL-1")

DEFAULT_S3_ENDPOINT = "https://s3.dataspace.copernicus.eu"
S3_BUCKET = "eodata"

ZIPPER_URL = "https://zipper.dataspace.copernicus.eu"


def _env(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return default


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Small settings bundle (env-driven, no pydantic dependency)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CdseSettings:
    username: str = field(default_factory=lambda: _env("CDSE_USERNAME"))
    password: str = field(default_factory=lambda: _env("CDSE_PASSWORD"))
    client_id: str = field(default_factory=lambda: _env("CDSE_CLIENT_ID"))
    client_secret: str = field(
        default_factory=lambda: _env("CDSE_CLIENT_SECRET", "CDSE_API_KEY")
    )
    lookback_hours: float = field(
        default_factory=lambda: _env_float("SAR_LOOKBACK_HOURS", DEFAULT_LOOKBACK_HOURS)
    )
    collections: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            c.strip()
            for c in _env(
                "CDSE_S1_COLLECTIONS", default=",".join(DEFAULT_GRD_COLLECTIONS)
            ).split(",")
            if c.strip()
        )
    )
    stac_url: str = field(
        default_factory=lambda: _env("CDSE_STAC_URL", default=STAC_URL)
    )
    token_url: str = field(
        default_factory=lambda: _env("CDSE_TOKEN_URL", default=TOKEN_URL)
    )
    s3_endpoint: str = field(default_factory=lambda: _env("CDSE_S3_ENDPOINT", DEFAULT_S3_ENDPOINT))
    s3_access_key: str = field(default_factory=lambda: _env("CDSE_S3_ACCESS_KEY"))
    s3_secret_key: str = field(default_factory=lambda: _env("CDSE_S3_SECRET_KEY"))
    refresh_before_seconds: int = 90
    stac_limit: int = field(
        default_factory=lambda: int(_env("CDSE_STAC_LIMIT", default="50"))
    )

    @property
    def has_client_credentials(self) -> bool:
        return bool(self.client_id and self.client_secret)

    @property
    def has_password_grant(self) -> bool:
        return bool(self.username and self.password)


# ---------------------------------------------------------------------------
# OAuth2 token manager
# ---------------------------------------------------------------------------
@dataclass
class CdseToken:
    access_token: str
    expires_at: float
    refresh_token: str | None = None
    grant: str = "unknown"


class TokenError(RuntimeError):
    """Raised when CDSE refuses to issue an access token."""


class CdseTokenManager:
    """Fetches, caches and auto-refreshes a CDSE OAuth2 access token.

    Grant strategy (in order of preference):
      1. password        (CDSE_USERNAME / CDSE_PASSWORD)   [primary per task]
      2. refresh_token   (if the previous grant returned one and it still works)
      3. client_credentials (CDSE_CLIENT_ID / CDSE_CLIENT_SECRET)   [fallback]
    """

    def __init__(
        self,
        *,
        username: str | None = None,
        password: str | None = None,
        client_id: str | None = None,
        client_secret: str | None = None,
        token_url: str | None = None,
        refresh_before_seconds: int = 90,
        http: httpx.Client | None = None,
    ) -> None:
        self._username = username
        self._password = password
        self._client_id = client_id
        self._client_secret = client_secret
        self._token_url = token_url or TOKEN_URL
        self._refresh_before = refresh_before_seconds
        self._lock = threading.Lock()
        self._token: CdseToken | None = None
        self._http = http

    # -- client ------------------------------------------------------------
    @property
    def http(self) -> httpx.Client:
        if self._http is None:
            self._http = httpx.Client(timeout=60)
        return self._http

    def close(self) -> None:
        if self._http is not None:
            self._http.close()
            self._http = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- public API --------------------------------------------------------
    @property
    def access_token(self) -> str:
        return self.token()

    def token(self, force: bool = False) -> str:
        """Return a valid access token, refreshing/obtaining when needed."""
        now = time.time()
        with self._lock:
            stale = not self._is_valid(self._token, now)
            expiring = bool(
                self._token and now >= self._token.expires_at - self._refresh_before
            )
            if force or stale or expiring:
                self._token = self._refresh()
            return self._token.access_token

    @staticmethod
    def _is_valid(token: CdseToken | None, now: float) -> bool:
        return bool(token and token.access_token and now < token.expires_at)

    def clear_cache(self) -> None:
        with self._lock:
            self._token = None

    # -- internals ---------------------------------------------------------
    def _refresh(self) -> CdseToken:
        # 1. refresh_token grant when we have one from a previous flow.
        if self._token and self._token.refresh_token:
            try:
                return self._obtain({"grant_type": "refresh_token",
                                     "refresh_token": self._token.refresh_token})
            except TokenError:
                logger.info("refresh_token grant failed; falling back to full auth")

        errors: list[str] = []
        # 2. password grant (primary).
        if self._username and self._password:
            try:
                return self._obtain({"grant_type": "password",
                                     "username": self._username,
                                     "password": self._password})
            except TokenError as exc:
                errors.append(f"password: {exc}")

        # 3. client_credentials grant (fallback).
        if self._client_id and self._client_secret:
            try:
                return self._obtain({"grant_type": "client_credentials",
                                     "client_id": self._client_id,
                                     "client_secret": self._client_secret})
            except TokenError as exc:
                errors.append(f"client_credentials: {exc}")

        if errors:
            raise TokenError("; ".join(errors))
        raise TokenError("no CDSE credentials configured "
                         "(set CDSE_USERNAME/CDSE_PASSWORD or CDSE_CLIENT_ID/CDSE_CLIENT_SECRET)")

    def _obtain(self, payload: dict[str, str]) -> CdseToken:
        try:
            response = self.http.post(self._token_url, data=payload)
        except httpx.HTTPError as exc:
            raise TokenError(f"token request failed: {exc}") from exc
        if response.status_code >= 400:
            raise TokenError(f"HTTP {response.status_code}: {response.text[:300]}")
        data = response.json()
        access_token = data.get("access_token")
        if not access_token:
            raise TokenError(f"no access_token in response: {data}")
        expires_in = float(data.get("expires_in", 300))
        logger.info("CDSE token granted via '%s' (expires_in=%ss)", payload["grant_type"], int(expires_in))
        return CdseToken(
            access_token=access_token,
            expires_at=time.time() + expires_in,
            refresh_token=data.get("refresh_token"),
            grant=payload["grant_type"],
        )


# ---------------------------------------------------------------------------
# Scene model
# ---------------------------------------------------------------------------
def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class S1Scene:
    """A single SENTINEL-1 scene (or minimal, searchable metadata about one)."""

    id: str
    title: str
    acquisition_time: datetime
    footprint: dict[str, Any]
    properties: dict[str, Any] = field(default_factory=dict)
    assets: dict[str, Any] = field(default_factory=dict)
    time_diff: timedelta = field(default_factory=lambda: timedelta(0))

    # -- construction from a STAC item -------------------------------------
    @classmethod
    def from_stac_item(cls, item: dict[str, Any], ref_time: datetime | None = None) -> S1Scene:
        props = item.get("properties", {}) or {}
        acq = _parse_datetime(props.get("datetime") or props.get("start_datetime"))
        if acq is None:
            acq = datetime.now(timezone.utc)
        scene = cls(
            id=item.get("id", ""),
            title=props.get("title", item.get("id", "")),
            acquisition_time=acq,
            footprint=item.get("geometry", {}),
            properties=props,
            assets=item.get("assets", {}) or {},
        )
        if ref_time is not None:
            ref = ref_time if ref_time.tzinfo else ref_time.replace(tzinfo=timezone.utc)
            scene.time_diff = abs(acq - ref)
        return scene

    # -- derived helpers ---------------------------------------------------
    @property
    def is_grd(self) -> bool:
        title = self.title.upper()
        ptype = str(self.properties.get("product:type") or self.properties.get("sar:product_type") or "")
        if "GRD" in title or "GRD" in ptype.upper():
            return "SLC" not in title.upper()
        return False

    @property
    def is_grdh(self) -> bool:
        title = self.title.upper()
        ptype = str(self.properties.get("product:type") or "")
        ptype = ptype.split("_")[0] if "_" in ptype else ptype
        res = str(self.properties.get("s1:resolution") or "")
        return "GRDH" in title or "GRDH" in ptype.upper() or res.upper() in {"HR", "HIGH"}

    @property
    def is_iw(self) -> bool:
        title = self.title.upper()
        mode = str(self.properties.get("sar:instrument_mode") or self.properties.get("s1:mode") or "")
        return "IW" in title.split("_")[:2] or mode.upper() == "IW"

    @property
    def is_cog(self) -> bool:
        return self.title.upper().endswith("_COG")

    @property
    def polarizations(self) -> list[str]:
        pol = self.properties.get("sar:polarizations") or self.properties.get("s1:polarization") or []
        if isinstance(pol, str):
            return [pol]
        return list(pol or [])

    @property
    def data_assets(self) -> list[dict[str, Any]]:
        """Per-polarisation full-resolution amplitude TIFF assets (vv/vh/...)."""
        out: list[dict[str, Any]] = []
        for asset in self.assets.values():
            if not isinstance(asset, dict):
                continue
            roles = asset.get("roles") or []
            href = asset.get("href") or ""
            if "data" in roles and href.endswith(".tiff"):
                out.append(asset)
        return out

    @property
    def thumbnail_url(self) -> str | None:
        thumb = self.assets.get("thumbnail") or {}
        return thumb.get("href") if isinstance(thumb, dict) else None

    @property
    def s3_root(self) -> str | None:
        """S3 root of the product (the ``...<title>.SAFE/`` folder), or None."""
        for asset in self.data_assets:
            href = asset.get("href") or ""
            if href.startswith("s3://"):
                marker = href.rfind(".SAFE/")
                if marker != -1:
                    return href[: marker + len(".SAFE")]
        return None

    def data_asset_map(self) -> dict[str, dict[str, Any]]:
        """polarisation -> {s3_uri, http_uri, size} for each amplitude TIFF."""
        out: dict[str, dict[str, Any]] = {}
        for name, asset in self.assets.items():
            if not isinstance(asset, dict):
                continue
            roles = asset.get("roles") or []
            href = asset.get("href") or ""
            if "data" not in roles or not href.endswith(".tiff"):
                continue
            alt = asset.get("alternate") or {}
            https = alt.get("https") or {}
            out[name] = {
                "s3_uri": href,
                "http_uri": https.get("href"),
                "size": asset.get("file:size"),
            }
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "acquisition_time": self.acquisition_time.isoformat(),
            "time_diff": self.time_diff.total_seconds(),
            "footprint": self.footprint,
            "is_grdh": self.is_grdh,
            "is_iw": self.is_iw,
            "is_cog": self.is_cog,
            "polarizations": self.polarizations,
            "s3_root": self.s3_root,
            "thumbnail_url": self.thumbnail_url,
        }

    # -- S3 / download helpers --------------------------------------------
    def s3_measurement_uris(self) -> list[str]:
        """S3 URIs of the full-resolution amplitude TIFFs (VV/VH/...)."""
        return [a["href"] for a in self.data_assets if (a.get("href") or "").startswith("s3://")]

    def http_download_uris(self) -> list[str]:
        """Authenticated HTTPS download URLs for the amplitude TIFFs.

        These go through the CDSE OData download gateway and need the Bearer
        token (``auth:refs: [oidc]``). Used by the pre-download job.
        """
        uris = []
        for asset in self.data_assets:
            alt = asset.get("alternate") or {}
            https = alt.get("https") or {}
            href = https.get("href")
            if href:
                uris.append(href)
        return uris

    def data_asset_sizes(self) -> dict[str, int]:
        out = {}
        for name, asset in self.assets.items():
            if not isinstance(asset, dict):
                continue
            roles = asset.get("roles") or []
            size = asset.get("file:size")
            if "data" in roles and size:
                out[name] = int(size)
        return out

    def cached_measurement_paths(
        self,
        *,
        scenes_dir_path: Path | None = None,
        polars: tuple[str, ...] = ("vv", "vh"),
    ) -> list[Path]:
        """Full-resolution measurement TIFFs already cached for this scene.

        Scans ``gis/scenes/<scene.id>/measurement/`` (produced by
        :func:`gis.prefetch_demo.cache_scene`) and returns local paths whose
        filename carries one of ``polars``.
        """
        base = (scenes_dir_path or scenes_dir()) / self.id / "measurement"
        if not base.is_dir():
            return []
        wanted = {p.lower() for p in polars}
        return [
            p
            for p in sorted(base.glob("*.tiff"))
            if any(f"-{pol}-" in p.name.lower() for pol in wanted)
        ]

    @contextmanager
    def open_rasterio(self, *paths: str, **kwargs: Any) -> Iterator[Any]:
        """Open the scene's amplitude imagery, local cache first.

        Priority:
          1. a locally pre-downloaded measurement TIFF (``gis/scenes/``),
             opened straight from disk - zero network.
          2. a CDSE S3 COG, streamed window-by-window via rasterio.

        Requires rasterio and, for the S3 path, CDSE S3 credentials.

        Usage: ``with scene.open_rasterio() as ds: array = ds.read(1)``
        Defaults to the first VV/VH measurement TIFF of the product.
        """
        import rasterio  # lazy import - optional dependency

        if not paths:
            local = self.cached_measurement_paths()
            if local:
                with rasterio.open(str(local[0]), **kwargs) as ds:
                    yield ds
                return

        uris = list(paths) if paths else self.s3_measurement_uris()
        if not uris:
            raise ValueError(f"scene {self.id} has no s3 measurement URIs")
        env = {
            "AWS_ACCESS_KEY_ID": os.getenv("CDSE_S3_ACCESS_KEY", ""),
            "AWS_SECRET_ACCESS_KEY": os.getenv("CDSE_S3_SECRET_KEY", ""),
            "AWS_ENDPOINT_URL": os.getenv("CDSE_S3_ENDPOINT", DEFAULT_S3_ENDPOINT),
            "AWS_REGION": os.getenv("CDSE_S3_REGION", "eu-central-1"),
        }
        with rasterio.Env(**env), rasterio.open(uris[0], **kwargs) as ds:
            yield ds


# ---------------------------------------------------------------------------
# Client
# ---------------------------------------------------------------------------
@dataclass
class SearchResult:
    scenes: list[S1Scene]
    collection: str
    query: dict[str, Any]

    @property
    def best(self) -> S1Scene | None:
        return self.scenes[0] if self.scenes else None


class SentinelClient:
    """High-level client for STAC scene discovery + token management."""

    def __init__(
        self,
        settings: CdseSettings | None = None,
        *,
        token_manager: CdseTokenManager | None = None,
        http: httpx.Client | None = None,
    ) -> None:
        self.settings = settings or CdseSettings()
        self._token_manager = token_manager or CdseTokenManager(
            username=self.settings.username,
            password=self.settings.password,
            client_id=self.settings.client_id,
            client_secret=self.settings.client_secret,
            token_url=self.settings.token_url,
            refresh_before_seconds=self.settings.refresh_before_seconds,
            http=http,
        )
        self._http = http

    # -- plumbing ----------------------------------------------------------
    @property
    def token(self) -> str:
        return self._token_manager.access_token

    def close(self) -> None:
        self._token_manager.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def http(self) -> httpx.Client:
        if self._http is None:
            self._http = self._token_manager.http
        return self._http

    def _auth_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    # -- STAC search -------------------------------------------------------
    def search(self,
               lat: float,
               lon: float,
               when: datetime | None = None,
               *,
               lookback_hours: float | None = None,
               limit: int | None = None) -> SearchResult:
        """Query the CDSE STAC API for SENTINEL-1 scenes intersecting a point.

        ``when`` defaults to now. The temporal filter is ``when ± lookback_hours``
        (default ``SAR_LOOKBACK_HOURS`` = 72h). The raw results are returned for
        ranking by :meth:`search_scene`.
        """
        when = when or datetime.now(timezone.utc)
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        lookback = lookback_hours or self.settings.lookback_hours
        start = when - timedelta(hours=lookback)
        end = when + timedelta(hours=lookback)

        payload = {
            "collections": list(self.settings.collections),
            "datetime": f"{start.isoformat().replace('+00:00','Z')}/{end.isoformat().replace('+00:00','Z')}",
            "intersects": {"type": "Point", "coordinates": [lon, lat]},
            "limit": limit or self.settings.stac_limit,
        }
        last_error: Exception | None = None
        for collection in self.settings.collections:
            attempt = dict(payload, collections=[collection])
            try:
                response = self.http.post(self.settings.stac_url, json=attempt,
                                          headers=self._auth_headers())
                if response.status_code >= 400:
                    logger.warning("STAC search failed for %s: %s", collection,
                                   response.text[:200])
                    last_error = RuntimeError(f"HTTP {response.status_code}: {response.text[:300]}")
                    continue
                data = response.json()
                features = data.get("features", []) or []
                scenes = [S1Scene.from_stac_item(f, ref_time=when) for f in features]
                return SearchResult(scenes=scenes, collection=collection, query=attempt)
            except httpx.HTTPError as exc:
                last_error = exc
                logger.warning("STAC search error for %s: %s", collection, exc)
        raise RuntimeError(f"STAC search failed for all collections: {last_error}")

    def search_scene(self,
                     lat: float,
                     lon: float,
                     when: datetime | None = None,
                     *,
                     lookback_hours: float | None = None,
                     prefer_iw: bool = True) -> S1Scene | None:
        """Return the nearest SENTINEL-1 GRD scene to (lat, lon) around ``when``.

        Ranking (all within ``when ± SAR_LOOKBACK_HOURS``):
          1. keep only GRD products (title/product_type contains "GRD", not SLC)
          2. prefer high-res "GRDH" products
          3. if ``prefer_iw``, prefer IW swath (EW/others only if no IW found)
          4. sort by absolute acquisition-time distance and return the closest
        """
        result = self.search(lat, lon, when, lookback_hours=lookback_hours)
        grd = [s for s in result.scenes if s.is_grd]
        if not grd:
            return None
        grdh = [s for s in grd if s.is_grdh] or grd
        if prefer_iw:
            iw = [s for s in grdh if s.is_iw]
            pool = iw if iw else grdh
        else:
            pool = grdh
        pool.sort(key=lambda s: s.time_diff)
        return pool[0] if pool else None


# ---------------------------------------------------------------------------
# Local scene cache helpers
# ---------------------------------------------------------------------------
def scenes_dir() -> Path:
    return Path(__file__).resolve().parent / "scenes"


def cache_index_path(scenes_dir_path: Path | None = None) -> Path:
    return (scenes_dir_path or scenes_dir()) / "index.json"


def load_cache_index(scenes_dir_path: Path | None = None) -> dict[str, Any]:
    path = cache_index_path(scenes_dir_path)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


def save_cache_index(index: dict[str, Any], scenes_dir_path: Path | None = None) -> Path:
    path = cache_index_path(scenes_dir_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index, indent=2), encoding="utf-8")
    return path


def cache_scene_meta(scene: S1Scene, scenes_dir_path: Path | None = None) -> Path:
    """Persist the searchable metadata of a scene (id/footprint/title/time).

    This is what makes a scene "in the local cache" even before bytes land on
    disk - the demo can render footprints and pick files without any network.
    """
    base = (scenes_dir_path or scenes_dir()) / scene.id
    base.mkdir(parents=True, exist_ok=True)
    meta_path = base / "scene.json"
    meta_path.write_text(json.dumps(scene.to_dict(), indent=2), encoding="utf-8")
    index = load_cache_index(scenes_dir_path)
    index[scene.id] = {"meta": str(meta_path)}
    save_cache_index(index, scenes_dir_path)
    return meta_path
