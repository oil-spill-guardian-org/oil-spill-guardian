"""Unit tests for the NASA GIBS browse client (offline, mocked httpx)."""
from datetime import date, datetime, timedelta, timezone

import httpx

from gis.gibs_client import (
    GIBSTileClient,
    GibsSettings,
    build_tile_url,
    tile_for_lonlat,
    tiles_for_bbox,
)

MUMBAI_BBOX = (68.0, 17.0, 76.0, 23.0)  # west, south, east, north


# ---------------------------------------------------------------------------
# pure URL / grid math (no network)
# ---------------------------------------------------------------------------
def test_tile_for_lonlat_known_value():
    # At zoom 0 there are 2 columns (each 180 deg); lon=0 -> col 1.
    col, row = tile_for_lonlat(0.0, 0.0, 0)
    assert (col, row) == (1, 0)
    # lon=-180 -> col 0, lat=90 -> row 0.
    assert tile_for_lonlat(-180.0, 90.0, 0) == (0, 0)


def test_tile_for_lonlat_mumbai_zoom(clamp_indices=()):
    # Mumbai centre ~ (72.9, 19.1): expect a valid in-range tile at zoom 8.
    col, row = tile_for_lonlat(72.9, 19.1, 8)
    assert 0 <= col < 320
    assert 0 <= row < 160


def test_tile_for_lonlat_clamps_out_of_range():
    assert tile_for_lonlat(-200.0, 120.0, 2) == (0, 0)
    ncol = 5  # zoom 2 in the real 250m tile matrix set
    nrow = 3
    assert tile_for_lonlat(200.0, -120.0, 2) == (ncol - 1, nrow - 1)


def test_tiles_for_bbox_covers_region():
    tiles = tiles_for_bbox(MUMBAI_BBOX, 6)
    assert tiles
    cols = {c for c, _ in tiles}
    rows = {r for _, r in tiles}
    assert len(cols) > 1 and len(rows) > 1


def test_build_tile_url():
    url = build_tile_url("BASE", "LYR", date(2024, 1, 15), 2, 3, 8)
    assert url == "BASE/LYR/default/2024-01-15/250m/8/3/2.jpeg"


def test_build_tile_url_with_token():
    url = build_tile_url("B", "L", date(2024, 1, 15), 1, 1, 5, token="abc")
    assert url.endswith("?token=abc")


# ---------------------------------------------------------------------------
# client (mocked transport)
# ---------------------------------------------------------------------------
def _make_client(handler):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return GIBSTileClient(http=http)


def _available_on(date_str: str):
    """Mock handler returning a JPEG tile only for ``date_str`` else 404."""

    def handler(request: httpx.Request) -> httpx.Response:
        if date_str in request.url.path:
            return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"\xff\xd8JPEG")
        return httpx.Response(404)

    return handler


def test_latest_available_picks_newest_date():
    today = datetime(2024, 1, 15, tzinfo=timezone.utc)
    # Only the tile from 3 days ago exists -> it must be picked.
    client = _make_client(_available_on("2024-01-12"))
    found = client.latest_available(20.0, 72.0, when=today, zoom=8)
    assert found == {"layer": "MODIS_Terra_CorrectedReflectance_TrueColor", "date": date(2024, 1, 12)}


def test_latest_available_prefers_same_day_when_available():
    today = datetime(2024, 1, 15, tzinfo=timezone.utc)
    client = _make_client(_available_on("2024-01-15"))
    found = client.latest_available(20.0, 72.0, when=today, zoom=8)
    assert found["date"] == date(2024, 1, 15)


def test_latest_available_none_after_lookback():
    today = datetime(2024, 1, 15, tzinfo=timezone.utc)
    # Only available 10 days back, beyond the default 7-day lookback.
    client = _make_client(_available_on("2024-01-05"))
    assert client.latest_available(20.0, 72.0, when=today, zoom=8, lookback_days=7) is None


def test_latest_imagery_summary_and_urls():
    client = _make_client(_available_on("2024-01-14"))
    info = client.latest_imagery(MUMBAI_BBOX, when=datetime(2024, 1, 15, tzinfo=timezone.utc), zoom=8)
    assert info is not None
    assert info["source"] == "gibs"
    assert info["date"] == "2024-01-14"
    assert info["tile_count"] == len(info["image_urls"]) > 0
    assert info["best"] in info["image_urls"]
    assert info["layer"] == "MODIS_Terra_CorrectedReflectance_TrueColor"
    assert "freshness_hours" in info
    # The emitted tile matches the GIBS template.
    sample = info["image_urls"][0]
    assert "/MODIS_Terra_CorrectedReflectance_TrueColor/default/2024-01-14/" in sample
    assert sample.endswith(".jpeg")


def test_latest_imagery_none_when_no_tile():
    client = _make_client(_available_on("2099-01-01"))  # never in lookback
    when = datetime(2024, 1, 15, tzinfo=timezone.utc)
    assert client.latest_imagery(MUMBAI_BBOX, when=when, zoom=8) is None


def test_probe_swallows_http_errors():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    client = _make_client(boom)
    assert client.probe_tile("L", date(2024, 1, 15), 1, 1, 5) is None
    assert client.has_tile("L", date(2024, 1, 15), 1, 1, 5) is False


def test_fetch_tile_metadata():
    client = _make_client(
        lambda req: httpx.Response(200, headers={"content-type": "image/jpeg"}, content=b"jpeg-data")
    )
    tile = client.fetch_tile("L", date(2024, 1, 15), 1, 1)
    assert tile["content_type"] == "image/jpeg"
    assert tile["bytes"] == 9


def test_settings_layers_split():
    settings = GibsSettings(layers=("A", "B"), zoom=5, lookback_days=3)
    client = GIBSTileClient(settings=settings, http=httpx.Client(transport=httpx.MockTransport(_available_on("2024-01-14"))))
    client._http = httpx.Client(transport=httpx.MockTransport(_available_on("2024-01-14")))
    found = client.latest_available(20.0, 72.0, when=datetime(2024, 1, 15, tzinfo=timezone.utc))
    assert found["layer"] == "A" and found["date"] == date(2024, 1, 14)
