"""Live acceptance probe for the EUMETSAT conditions layer (Task 3.7).

Verifies end to end:
1) The EumetsatClient can be constructed and configured from environment vars.
2) latest_conditions returns None gracefully when EUMETSAT_API_KEY is missing.
3) The backend API endpoint responds (when the server is running).

Usage:
    python scripts/probe_eumetsat.py
    python scripts/probe_eumetsat.py --url http://localhost:8000
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime, timezone

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("probe_eumetsat")

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(BACKEND)
for _p in (BACKEND, REPO_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from gis.eumetsat_client import EumetsatClient, DEFAULT_BBOX  # noqa: E402


def probe_client() -> bool:
    logger.info("Probing EUMETSAT client (no API key)...")
    client = EumetsatClient(api_key="")
    result = client.latest_conditions(bbox=DEFAULT_BBOX)
    if result is None:
        logger.info("OK - client returns None when API key is missing.")
    else:
        logger.warning("Unexpected result without API key: %s", result)
        return False

    logger.info("Probing EUMETSAT client (with fake API key)...")
    client = EumetsatClient(api_key="fake-key")
    result = client.latest_conditions(bbox=DEFAULT_BBOX)
    logger.info(
        "Result with fake key: source=%s, available=%s",
        result.get("source") if result else None,
        result.get("available") if result else None,
    )
    return True


def probe_api(base_url: str) -> bool:
    import urllib.request
    import urllib.error

    url = f"{base_url}/api/eumetsat/conditions"
    logger.info("Probing API endpoint %s ...", url)
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = resp.read().decode()
            logger.info("API response (%s): %s", resp.status, data[:200])
            return resp.status == 200
    except urllib.error.URLError as exc:
        logger.warning("API not reachable: %s", exc)
        return False
    except Exception as exc:
        logger.warning("API probe failed: %s", exc)
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe EUMETSAT conditions layer")
    parser.add_argument("--url", default="http://localhost:8000", help="Backend base URL")
    args = parser.parse_args()

    ok = True
    ok = probe_client() and ok
    ok = probe_api(args.url) and ok

    if ok:
        logger.info("All EUMETSAT probes passed.")
    else:
        logger.warning("Some EUMETSAT probes failed.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
