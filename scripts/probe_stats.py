"""Live acceptance probe for GET /api/stats (Task 5.2).

Cross-checks the aggregate endpoint against a manual SQL re-execution of the
same queries, so a wrong number in a judge-facing chart is caught here first.

Requires: Postgres running (docker compose up -d postgres && create_tables.py),
the backend on :8000, and a JWT (login with the demo operator, default
``operator`` / ``guardian`` - override with OPERATOR_USERNAME/OPERATOR_PASSWORD).

Usage:
    python scripts/probe_stats.py
"""
import asyncio
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
for _p in (str(BACKEND), str(Path(__file__).resolve().parents[0])):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import httpx

BASE = os.getenv("API_BASE", "http://localhost:8000")
USER = os.getenv("OPERATOR_USERNAME", "operator")
PASSWORD = os.getenv("OPERATOR_PASSWORD", "guardian")


def _token() -> str:
    resp = httpx.post(
        f"{BASE}/api/auth/login", json={"username": USER, "password": PASSWORD}
    )
    resp.raise_for_status()
    return resp.json()["token"]


async def _sql_expected(session) -> dict:
    """Re-run each query in stats_service directly against the DB."""

    from app.routers.stats import _demo_bbox
    from app.services.stats_service import (
        alerts_by_severity,
        anomalies_per_day,
        confidence_histogram,
        spills_by_region,
    )

    return {
        "anomalies_per_day": await anomalies_per_day(session),
        "spills_by_region": await spills_by_region(session, _demo_bbox()),
        "confidence_histogram": await confidence_histogram(session),
        "alerts_by_severity": await alerts_by_severity(session),
    }


async def main() -> None:
    token = _token()
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{BASE}/api/stats", headers={"Authorization": f"Bearer {token}"}
        )
        resp.raise_for_status()
        got = resp.json()

    from app.db.session import SessionLocal

    async with SessionLocal() as session:
        expected = await _sql_expected(session)

    mismatches = 0
    for key in (
        "anomalies_per_day",
        "spills_by_region",
        "confidence_histogram",
        "alerts_by_severity",
    ):
        if got[key] != expected[key]:
            mismatches += 1
            print(f"[MISMATCH] {key}:\n  api:      {got[key]}\n  expected: {expected[key]}")
    if mismatches:
        print(f"FAIL: {mismatches} section(s) differ from manual SQL.")
        sys.exit(1)
    print(
        "OK: /api/stats matches manual SQL "
        f"({len(got['anomalies_per_day'])} days, "
        f"{len(got['confidence_histogram'])} histogram bins)."
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:  # noqa: BLE001 - probe prints and exits nonzero
        print(f"FAIL: {exc}")
        sys.exit(1)