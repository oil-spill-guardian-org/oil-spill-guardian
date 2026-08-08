"""AISHub HTTP polling service for vessel data.

Replaces AISStream WebSocket with simple HTTP requests.
Rate limit: max 1 request per minute (enforced internally).
"""
import time
import urllib.request
import json
from datetime import datetime, timezone
from typing import List, Dict, Optional
from ..config import settings


class AISHubService:
    BASE_URL = "https://data.aishub.net/ws.php"

    def __init__(self):
        self.username = settings.aishub_username
        self.last_call = 0

    def _build_url(
        self,
        latmin: float = -90,
        latmax: float = 90,
        lonmin: float = -180,
        lonmax: float = 180,
        mmsi: Optional[List[int]] = None,
        interval: int = 10,
    ) -> str:
        params = {
            "format": 1,
            "output": "json",
            "compress": 0,
            "latmin": latmin,
            "latmax": latmax,
            "lonmin": lonmin,
            "lonmax": lonmax,
            "interval": interval,
        }
        if self.username:
            params["username"] = self.username
        if mmsi:
            params["mmsi"] = ",".join(str(m) for m in mmsi)
        qs = "&".join(f"{k}={v}" for k, v in params.items())
        return f"{self.BASE_URL}?{qs}"

    def _enforce_rate_limit(self):
        elapsed = time.time() - self.last_call
        if elapsed < 60:
            time.sleep(60 - elapsed + 1)
        self.last_call = time.time()

    def get_positions(
        self,
        latmin: float = -90,
        latmax: float = 90,
        lonmin: float = -180,
        lonmax: float = 180,
        mmsi: Optional[List[int]] = None,
    ) -> Optional[List[Dict]]:
        """Fetch vessel positions from AISHub. Waits if rate-limited."""
        if not self.username:
            print("[AISHub] WARNING: Set AISHUB_USERNAME in .env for reliable access.")

        self._enforce_rate_limit()
        url = self._build_url(latmin, latmax, lonmin, lonmax, mmsi)

        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "OilSpillGuardian/1.0"}
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                if not raw:
                    print("[AISHub] Empty response (HTTP 200) - check username/plan.")
                    return None
                data = json.loads(raw.decode())
                positions = data.get("positions", [])
                print(
                    f"[AISHub] {len(positions)} vessels fetched at "
                    f"{datetime.now(timezone.utc).replace(tzinfo=None).isoformat()}Z"
                )
                return positions
        except Exception as e:
            print(f"[AISHub] Fetch failed: {e}")
            return None
