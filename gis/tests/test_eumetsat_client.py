"""Unit tests for the EUMETSAT client (gis/eumetsat_client.py).

Follows the same injectable-httpx pattern as test_gibs_client.py so every
test runs fully offline with no network calls.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND.parent
for _p in (str(BACKEND), str(REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from gis.eumetsat_client import EumetsatClient, _env  # noqa: E402

WHEN = datetime(2024, 1, 15, 12, 0, tzinfo=timezone.utc)
BBOX = (40.0, -40.0, 120.0, 30.0)


class FakeResponse:
    def __init__(self, status_code, json_data):
        self.status_code = status_code
        self._json = json_data
        self.text = ""

    def json(self):
        return self._json


class FakeClient:
    def __init__(self, response):
        self._response = response
        self.calls = []

    def get(self, path, params=None):
        self.calls.append((path, params))
        return self._response

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def fake_item(image_url, item_id="EUM-001"):
    return {
        "features": [
            {
                "id": item_id,
                "properties": {"publicationDate": "2024-01-15T10:30:00Z"},
                "assets": {
                    "image": {"href": image_url, "type": "image/jpeg"}
                },
            }
        ]
    }


def test_returns_none_when_no_api_key():
    client = EumetsatClient(api_key="")
    assert client.latest_conditions(bbox=BBOX, when=WHEN) is None


def test_returns_none_when_api_key_none():
    client = EumetsatClient(api_key=None)
    assert client.latest_conditions(bbox=BBOX, when=WHEN) is None


def test_returns_none_when_no_features(monkeypatch):
    monkeypatch.setenv("EUMETSAT_API_KEY", "fake-key")
    fake = FakeClient(FakeResponse(200, {"features": []}))
    client = EumetsatClient(api_key="fake-key", http_client=fake)
    assert client.latest_conditions(bbox=BBOX, when=WHEN) is None


def test_returns_payload_on_success(monkeypatch):
    monkeypatch.setenv("EUMETSAT_API_KEY", "fake-key")
    fake = FakeClient(FakeResponse(200, fake_item("http://example/tile.jpg")))
    client = EumetsatClient(api_key="fake-key", http_client=fake)
    result = client.latest_conditions(bbox=BBOX, when=WHEN)
    assert result is not None
    assert result["source"] == "eumetsat"
    assert result["image_url"] == "http://example/tile.jpg"
    assert result["date"] == "2024-01-15"
    assert result["freshness_hours"] == 1.5


def test_falls_back_to_thumbnail_asset(monkeypatch):
    monkeypatch.setenv("EUMETSAT_API_KEY", "fake-key")
    item = {
        "features": [
            {
                "id": "EUM-002",
                "properties": {"publicationDate": "2024-01-15T10:30:00Z"},
                "assets": {
                    "thumbnail": {"href": "http://example/thumb.jpg", "type": "image/png"}
                },
            }
        ]
    }
    fake = FakeClient(FakeResponse(200, item))
    client = EumetsatClient(api_key="fake-key", http_client=fake)
    result = client.latest_conditions(bbox=BBOX, when=WHEN)
    assert result is not None
    assert result["image_url"] == "http://example/thumb.jpg"


def test_returns_none_when_no_image_asset(monkeypatch):
    monkeypatch.setenv("EUMETSAT_API_KEY", "fake-key")
    item = {
        "features": [
            {
                "id": "EUM-003",
                "properties": {"publicationDate": "2024-01-15T10:30:00Z"},
                "assets": {
                    "metadata": {"href": "http://example/meta.json", "type": "application/json"}
                },
            }
        ]
    }
    fake = FakeClient(FakeResponse(200, item))
    client = EumetsatClient(api_key="fake-key", http_client=fake)
    assert client.latest_conditions(bbox=BBOX, when=WHEN) is None


def test_http_error_returns_none(monkeypatch):
    monkeypatch.setenv("EUMETSAT_API_KEY", "fake-key")
    fake = FakeClient(FakeResponse(500, {}))
    client = EumetsatClient(api_key="fake-key", http_client=fake)
    assert client.latest_conditions(bbox=BBOX, when=WHEN) is None


def test_exception_returns_none(monkeypatch):
    monkeypatch.setenv("EUMETSAT_API_KEY", "fake-key")

    class ExplodingClient:
        def get(self, path, params=None):
            raise RuntimeError("network down")
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    client = EumetsatClient(api_key="fake-key", http_client=ExplodingClient())
    assert client.latest_conditions(bbox=BBOX, when=WHEN) is None


def test_collection_id_from_env(monkeypatch):
    monkeypatch.setenv("EUMETSAT_API_KEY", "fake-key")
    monkeypatch.setenv("EUMETSAT_COLLECTION_ID", "MY:COLLECTION")
    fake = FakeClient(FakeResponse(200, {"features": []}))
    client = EumetsatClient(api_key="fake-key", http_client=fake)
    client.latest_conditions(bbox=BBOX, when=WHEN)
    assert fake.calls[0][0] == "/collections/MY:COLLECTION/items"


def test_env_helper_reads_first_variable():
    import os
    os.environ["EUMETSAT_FIRST"] = "alpha"
    os.environ["EUMETSAT_SECOND"] = "beta"
    try:
        assert _env("EUMETSAT_FIRST", "EUMETSAT_SECOND", default="gamma") == "alpha"
        assert _env("MISSING", default="fallback") == "fallback"
    finally:
        del os.environ["EUMETSAT_FIRST"]
        del os.environ["EUMETSAT_SECOND"]
