"""Kpler AIS API service for vessel data.

Uses Kpler REST API.
Rate limit: 300 requests per minute.
"""
import base64
import time
import urllib.request
import urllib.parse
import json
from datetime import datetime, timezone
from typing import List, Dict, Optional
from ..config import settings


class KplerAISService:
    BASE_URL = "https://api.kpler.com/v2/maritime/ais-latest"

    def __init__(self):
        self.api_key = settings.kpler_api_key
        self.last_call = 0

    def _build_basic_auth_header(self) -> str:
        # Kpler API key is already a base64-encoded Basic Auth credential.
        # Use it directly without re-encoding.
        return "Basic " + self.api_key

    def _build_bbox_filter(self, latmin, latmax, lonmin, lonmax):
        return "BBOX(position, " + str(lonmin) + ", " + str(latmin) + ", " + str(lonmax) + ", " + str(latmax) + ")"

    def get_positions(self, latmin=-90, latmax=90, lonmin=-180, lonmax=180, limit=1000):
        if not self.api_key:
            print("[Kpler] ERROR: Set KPLER_API_KEY in .env")
            return None

        elapsed = time.time() - self.last_call
        if elapsed < 0.3:
            time.sleep(0.3 - elapsed)
        self.last_call = time.time()

        bbox_filter = self._build_bbox_filter(latmin, latmax, lonmin, lonmax)
        params = {
            "filter": bbox_filter,
            "format": "json",
            "limit": limit,
            "fields": "mmsi,longitude,latitude,sog,cog,heading,navStatus,vesselName"
        }
        url = self.BASE_URL + "?" + urllib.parse.urlencode(params)

        try:
            auth_header = self._build_basic_auth_header()
            req = urllib.request.Request(url, headers={
                "Authorization": auth_header,
                "Accept": "application/json"
            })
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode())
                features = data.get("features", [])
                positions = []
                for feature in features:
                    props = feature.get("properties", {})
                    geom = feature.get("geometry", {})
                    coords = geom.get("coordinates", [0, 0])
                    positions.append({
                        "MMSI": props.get("mmsi"),
                        "NAME": props.get("vesselName", ""),
                        "LATITUDE": coords[1] if len(coords) > 1 else 0,
                        "LONGITUDE": coords[0] if coords else 0,
                        "SOG": props.get("sog"),
                        "COG": props.get("cog"),
                        "HEADING": props.get("heading"),
                        "NAVSTAT": props.get("navStatus"),
                        "TIMESTAMP": props.get("posDt", datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z")
                    })
                print("[Kpler] " + str(len(positions)) + " vessels fetched")
                return positions
        except Exception as e:
            print("[Kpler] Fetch failed: " + str(e))
            return None