"""DataDocked AIS API service for vessel data.

Uses DataDocked REST API for circular area search.
Rate limit: 50 requests/min. Cost: 10 credits per request.
Coverage: terrestrial AIS only.
"""
import time
import urllib.request
import urllib.parse
import json
from datetime import datetime, timezone
from typing import List, Dict, Optional
from ..config import settings


class DataDockedService:
    BASE_URL = "https://datadocked.com/api/vessels_operations/get-vessels-by-area"

    def __init__(self):
        self.api_key = settings.datadocked_api_key
        self.last_call = 0

    def _headers(self) -> dict:
        return {
            "x-api-key": self.api_key,
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        }

    def get_positions(
        self,
        latitude: float,
        longitude: float,
        circle_radius: int = 50,
        limit: int = 1000,
    ) -> Optional[List[Dict]]:
        """Get vessels within a circular area.

        Args:
            latitude: Center latitude (up to 1 decimal place)
            longitude: Center longitude (up to 1 decimal place)
            circle_radius: Search radius in km (max 50)
            limit: Max results

        Returns:
            List of normalized vessel dicts, or None on failure.
        """
        if not self.api_key:
            print("[DataDocked] ERROR: Set DATADOCKED_API_KEY in .env")
            return None

        elapsed = time.time() - self.last_call
        if elapsed < 1.2:
            time.sleep(1.2 - elapsed)
        self.last_call = time.time()

        params = {
            "latitude": round(float(latitude), 1),
            "longitude": round(float(longitude), 1),
            "circle_radius": int(circle_radius),
        }
        url = self.BASE_URL + "?" + urllib.parse.urlencode(params)

        try:
            req = urllib.request.Request(url, headers=self._headers())
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                data = json.loads(raw)
                vessels = data.get("vessels", [])
                if not isinstance(vessels, list):
                    vessels = []
                positions = []
                for v in vessels:
                    positions.append({
                        "MMSI": v.get("mmsi"),
                        "NAME": v.get("name", ""),
                        "LATITUDE": float(v.get("latitude", 0) or 0),
                        "LONGITUDE": float(v.get("longitude", 0) or 0),
                        "SOG": float(v.get("speed", 0) or 0),
                        "COG": float(v.get("course", 0) or 0) if v.get("course") else None,
                        "HEADING": float(v.get("heading", 0) or 0) if v.get("heading") else None,
                        "NAVSTAT": None,
                        "TYPE": None,
                        "DRAUGHT": None,
                        "DEST": "",
                        "ETA": "",
                        "TIMESTAMP": datetime.now(timezone.utc).replace(tzinfo=None).isoformat() + "Z",
                    })
                print(f"[DataDocked] {len(positions)} vessels fetched")
                return positions
        except Exception as e:
            print(f"[DataDocked] Fetch failed: {type(e).__name__}: {e}")
            body = ""
            if hasattr(e, "read"):
                try:
                    body = e.read().decode()[:300]
                except Exception:
                    pass
            if body:
                print(f"[DataDocked] Response body: {body}")
            return None
