"""Throwaway probe for Copernicus Data Space Ecosystem (CDSE).
1) Obtains an OAuth2 access token via the client-credentials flow.
2) Calls the STAC search endpoint and prints a JSON response.

Reads CDSE_CLIENT_ID / CDSE_CLIENT_SECRET from .env.
For info only, never committed with keys.
"""
import json
import os
import sys
from pathlib import Path

import httpx

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:
    pass

TOKEN_URL = "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token"
STAC_URL = "https://stac.dataspace.copernicus.eu/v1/search"
CLIENT_ID = os.getenv("CDSE_CLIENT_ID", "")
CLIENT_SECRET = os.getenv("CDSE_CLIENT_SECRET", "")


def mask(token: str) -> str:
    return token[:18] + "..." if len(token) > 18 else "(short)"


def main() -> None:
    print("[probe_cdse] obtaining token via client-credentials...")
    with httpx.Client(timeout=30) as client:
        r = client.post(
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
            },
        )
        print(f"[probe_cdse] token endpoint HTTP {r.status_code}")
        r.raise_for_status()
        data = r.json()
        token = data["access_token"]
        print(f"[probe_cdse] SUCCESS: got access_token ({mask(token)}), "
              f"expires_in={data.get('expires_in')}s")

        print("\n[probe_cdse] calling STAC search...")
        parts = os.getenv("AIS_BBOX", "17,68,23,76").split(",")
        if len(parts) != 4:
            print("[probe_cdse] ERROR: AIS_BBOX must have 4 comma-separated values (latmin,lonmin,latmax,lonmax)")
            sys.exit(1)
        south, west, north, east = (float(x) for x in parts)
        headers = {"Authorization": f"Bearer {token}"}
        payload = {
            "collections": ["sentinel-2-l2a"],
            "bbox": [west, south, east, north],
            "limit": 2,
        }
        sr = client.post(STAC_URL, json=payload, headers=headers)
        print(f"[probe_cdse] STAC search HTTP {sr.status_code}")
        sr.raise_for_status()
        sj = sr.json()
        feats = sj.get("features", [])
        print(f"[probe_cdse] SUCCESS: STAC returned {len(feats)} feature(s), "
              f"matched={sj.get('numberMatched')}")
        for f in feats:
            print(
                "  -", f.get("id"),
                "| datetime:", f.get("properties", {}).get("datetime"),
            )


if __name__ == "__main__":
    main()
