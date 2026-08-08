"""Unit tests for the Sentinel/CDSE client (no network, mocked httpx)."""
import json
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from gis.sentinel_client import (
    CdseSettings,
    CdseToken,
    CdseTokenManager,
    S1Scene,
    SentinelClient,
    TokenError,
    cache_scene_meta,
    load_cache_index,
    scenes_dir,
)

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
TOKEN_HIT = "/auth/realms/CDSE/protocol/openid-connect/token"
STAC_HIT = "/v1/search"


def token_response(expires_in=300, refresh_token=None):
    data = {
        "access_token": "tok-" + str(int(time.time() * 1_000_000)),
        "expires_in": expires_in,
        "token_type": "Bearer",
    }
    if refresh_token:
        data["refresh_token"] = refresh_token
    return httpx.Response(200, json=data)


def stac_response(*items):
    return httpx.Response(200, json={"type": "FeatureCollection", "features": list(items)})


def make_item(
    scene_id,
    *,
    title=None,
    dt="2024-01-15T04:30:00Z",
    iw=True,
    pols=("VV", "VH"),
    cog=True,
    grdh=True,
):
    title = title or scene_id
    props = {"title": title, "datetime": dt, "sar:polarizations": list(pols)}
    if iw:
        props["sar:instrument_mode"] = "IW"
    if grdh:
        props["product:type"] = "IW_GRDH_1S" if iw else "EW_GRDM_1S"
    suffix = "_COG" if cog else ""
    root = f"s3://eodata/Sentinel-1/SAR/IW_GRDH_1S-COG/2024/01/13/{title}{suffix}.SAFE"
    assets = {}
    for pol in pols:
        low = pol.lower()
        assets[low] = {
            "href": f"{root}/measurement/s1a-iw-grd-{low}-20240113t010305-20240113t010330-052081-064b6d-002-cog.tiff",
            "roles": ["data"],
            "file:size": 484_000_000,
            "alternate": {"https": {"href": f"https://download.dataspace.copernicus.eu/odata/{scene_id}",
                                    "auth:refs": ["oidc"]}},
        }
    assets["thumbnail"] = {"href": f"https://datahub.creodias.eu/odata/v1/Assets({scene_id})/$value",
                           "roles": ["thumbnail"]}
    return {
        "type": "Feature",
        "id": scene_id,
        "geometry": {"type": "Polygon",
                     "coordinates": [[[70.0, 18.0], [74.0, 18.0], [74.0, 22.0], [70.0, 22.0], [70.0, 18.0]]]},
        "properties": props,
        "assets": assets,
    }


def make_tm(handler, **kwargs):
    kwargs.setdefault("client_id", "cid")
    kwargs.setdefault("client_secret", "secret")
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return CdseTokenManager(**kwargs, http=http)


def make_client(scene_handler, settings=None):
    """SentinelClient whose STAC calls hit scene_handler, token via default flow."""
    def all_requests(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return token_response()
        return scene_handler(request)

    http = httpx.Client(transport=httpx.MockTransport(all_requests))
    mgr = CdseTokenManager(client_id="cid", client_secret="secret", http=http)
    return SentinelClient(settings=settings, token_manager=mgr, http=http)


# ---------------------------------------------------------------------------
# token helper
# ---------------------------------------------------------------------------
def test_password_grant_preferred_over_client_credentials():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(request.content.decode())
        return token_response()

    m = make_tm(handler, username="u", password="p")
    assert m.token()
    first = bodies[0]
    assert "grant_type=password" in first
    assert "username=u" in first


def test_falls_back_to_client_credentials_when_password_grant_fails():
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        bodies.append(body)
        if "grant_type=password" in body:
            return httpx.Response(401, text="invalid_grant")
        return token_response()

    m = make_tm(handler, username="u", password="p")
    token = m.token()
    assert token.startswith("tok-")
    assert any("grant_type=password" in b for b in bodies)
    assert any("grant_type=client_credentials" in b for b in bodies)


def test_raises_when_no_credentials_configured():
    m = CdseTokenManager(
        http=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    )
    with pytest.raises(TokenError):
        m.token()


def test_token_is_cached_and_not_fetched_twice():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return token_response()

    m = make_tm(handler)
    assert m.token() == m.token() == m.token()
    assert calls["n"] == 1


def test_token_auto_refreshes_before_expiry():
    tokens = []

    def handler(request):
        t = token_response(expires_in=1)
        tokens.append(t.json()["access_token"])
        return t

    m = make_tm(handler)
    first = m.token()
    time.sleep(0.15)
    second = m.token()  # within refresh_before window -> must re-obtain
    assert first != second
    assert len(tokens) == 2


def test_refresh_token_grant_reused_when_expiring():
    order = []

    def handler(request):
        body = request.content.decode()
        order.append(body)
        if "grant_type=refresh_token" in body:
            return token_response(expires_in=300)
        return token_response(expires_in=300, refresh_token="rt-abc")

    m = make_tm(handler, username="u", password="p")
    m.token()  # password grant -> stores refresh_token
    m._token = CdseToken(access_token="expired", expires_at=time.time() - 1,
                         refresh_token="rt-abc")
    m.token()  # must pick the refresh_token grant
    assert any("grant_type=refresh_token" in b and "refresh_token=rt-abc" in b for b in order)


def test_client_credentials_works_without_password():
    def handler(request):
        return token_response()

    m = make_tm(handler)
    assert m.token()


# ---------------------------------------------------------------------------
# S1Scene parsing
# ---------------------------------------------------------------------------
def test_scene_parses_assets_and_properties():
    item = make_item("S1A_IW_GRDH_1SDV_20240113T010305_20240113T010330_COG",
                     dt="2024-01-13T01:03:05.719202Z")
    scene = S1Scene.from_stac_item(item)
    assert scene.is_grd and scene.is_grdh and scene.is_iw and scene.is_cog
    assert scene.polarizations == ["VV", "VH"]
    assert scene.s3_root.endswith(".SAFE")
    assert len(scene.s3_measurement_uris()) == 2
    assert all(u.startswith("s3://") for u in scene.s3_measurement_uris())
    assert len(scene.http_download_uris()) == 2
    assert scene.thumbnail_url.startswith("https://")
    assert scene.data_asset_map()["vv"]["http_uri"].startswith("https://")
    assert scene.data_asset_map()["vv"]["size"] == 484_000_000
    assert scene.footprint["type"] == "Polygon"


def test_scene_slc_not_grd():
    item = make_item("S1A_IW_SLC__1SDV_20240113", dt="2024-01-13T01:03:05Z", iw=True)
    item["properties"]["title"] = "S1A_IW_SLC__1SDV_20240113T..._..._001.SAFE"
    scene = S1Scene.from_stac_item(item)
    assert not scene.is_grd


# ---------------------------------------------------------------------------
# search_scene ranking
# ---------------------------------------------------------------------------
def test_search_scene_returns_nearest_grdh_iw_and_filters_slc():
    ref = datetime(2024, 1, 15, 5, 0, 0, tzinfo=timezone.utc)
    items = [
        make_item("S1A_IW_GRDH_1SDV_20240113T010305_20240113T010330_CO_06", dt="2024-01-13T01:03:05Z"),
        make_item("S1B_EW_GRDM_1SDV_20240115T024500_20240115T024512", dt="2024-01-15T02:45:00Z", iw=False, grdh=False),
        make_item("S1A_IW_GRDH_1SDV_20240115T043000_20240115T043025", dt="2024-01-15T04:30:00Z"),
        make_item("S1A_IW_SLC__1SDV_20240115T044000", dt="2024-01-15T04:40:00Z"),
    ]
    items[3]["properties"]["title"] = "S1A_IW_SLC__1SDV_20240115T044000_SLC.SAFE"

    def handler(request):
        return stac_response(*items)

    client = make_client(handler)
    scene = client.search_scene(lat=20.0, lon=72.0, when=ref)
    assert scene is not None
    assert scene.id == "S1A_IW_GRDH_1SDV_20240115T043000_20240115T043025"
    assert not scene.title.startswith("S1A_IW_SLC")


def test_search_scene_returns_none_when_only_slc():
    item = make_item("S1A_IW_SLC__1SDV_20240115T044000", dt="2024-01-15T04:40:00Z")
    def handler(req):
        return stac_response(item)

    client = make_client(handler)
    scene = client.search_scene(lat=20.0, lon=72.0, when=datetime(2024, 1, 15, 5, tzinfo=timezone.utc))
    assert scene is None


def test_search_payload_uses_lookback_window_and_point():
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        captured["json"] = payload
        captured["auth"] = request.headers.get("authorization", "")
        return stac_response()

    client = make_client(handler)
    when = datetime(2024, 1, 15, 5, 0, 0, tzinfo=timezone.utc)
    client.search(lat=20.0, lon=72.0, when=when, lookback_hours=72)
    payload = captured["json"]
    assert payload["intersects"]["coordinates"] == [72.0, 20.0]
    # search() tries one collection per request, starting with the current one
    assert payload["collections"] == ["sentinel-1-grd"]
    start_s, end_s = payload["datetime"].split("/")
    start = datetime.fromisoformat(start_s.replace("Z", "+00:00"))
    end = datetime.fromisoformat(end_s.replace("Z", "+00:00"))
    assert start == when - timedelta(hours=72)
    assert end == when + timedelta(hours=72)
    assert captured["auth"] == "Bearer " + client.token


def test_search_timeout_falls_back_to_next_collection():
    def handler(req):
        payload = json.loads(req.content)
        if payload["collections"] == ["sentinel-1-grd"]:
            raise httpx.ReadTimeout("slow")
        return stac_response(make_item("x", dt="2024-01-15T04:30:00Z"))

    client = make_client(handler)
    result = client.search(lat=20.0, lon=72.0, when=datetime(2024, 1, 15, 5, tzinfo=timezone.utc))
    assert result.collection == "SENTINEL-1"
    assert result.best is not None


def test_collection_override_from_settings():
    def handler(req):
        payload = json.loads(req.content)
        assert payload["collections"] == ["sentinel-1-grd"]
        return stac_response()

    client = make_client(handler,
                          settings=CdseSettings(collections=("sentinel-1-grd",)))
    client.search(lat=20.0, lon=72.0)
    assert True


# ---------------------------------------------------------------------------
# cache helpers
# ---------------------------------------------------------------------------
def test_cache_helpers_write_metadata_and_index(tmp_path):
    scene = S1Scene.from_stac_item(make_item("SC1"))
    meta = cache_scene_meta(scene, scenes_dir_path=tmp_path / "scenes")
    assert meta.exists()
    index = load_cache_index(tmp_path / "scenes")
    assert "SC1" in index
    saved = json.loads(meta.read_text())
    assert saved["title"].startswith("SC1")
    assert saved["footprint"]["type"] == "Polygon"
    assert (tmp_path / "scenes" / "SC1").is_dir()


def test_default_scenes_dir_exists():
    assert scenes_dir().is_dir()
    assert (scenes_dir() / ".gitkeep").exists()


# ---------------------------------------------------------------------------
# local measurement read path
# ---------------------------------------------------------------------------
def test_cached_measurement_paths_finds_local_vv(tmp_path):
    path = tmp_path / "SC2" / "measurement" / "s1a-iw-grd-vv-20230101t010000-001-cog.tiff"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x")
    (path.parent / "s1a-iw-grd-vh-20230101t010000-001-cog.tiff").write_bytes(b"x")
    scene = S1Scene.from_stac_item(make_item("SC2"))
    found = scene.cached_measurement_paths(scenes_dir_path=tmp_path, polars=("vv",))
    assert found == [path]


def test_open_rasterio_prefers_local_measurement(tmp_path, monkeypatch):
    import rasterio

    from gis import sentinel_client as gs

    local = tmp_path / "SC3" / "measurement" / "s1a-iw-grd-vv-001-cog.tiff"
    local.parent.mkdir(parents=True)
    local.write_bytes(b"tiled")
    monkeypatch.setattr(gs, "scenes_dir", lambda: tmp_path)

    opened: list[str] = []

    class FakeDS:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return None

    def fake_open(path, **kwargs):
        opened.append(str(path))
        return FakeDS()

    monkeypatch.setattr(rasterio, "open", fake_open)
    scene = S1Scene.from_stac_item(make_item("SC3"))

    with scene.open_rasterio() as ds:
        assert ds is not None
    assert opened == [str(local)]


def test_raster_opens_rejects_corrupt_tiff(tmp_path):
    from gis.prefetch_demo import raster_opens

    bad = tmp_path / "corrupt.tiff"
    bad.write_bytes(b"II*\x00" + b"\x00" * 256 + b"garbage")
    assert raster_opens(bad) is False

    import numpy as np
    import rasterio

    good = tmp_path / "good.tiff"
    with rasterio.open(good, "w", driver="GTiff", width=8, height=8, count=1,
                       dtype="uint8") as dst:
        dst.write(np.zeros((8, 8), dtype="uint8"), 1)
    assert raster_opens(good) is True