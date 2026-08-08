"""Create all database tables by running ``metadata.create_all``.

The script is **idempotent**: ``create_all`` leaves existing objects untouched,
so it is safe to run any number of times (run it twice to verify).

Run from the repository root:

    python scripts/create_tables.py

or from inside ``scripts/``:

    python create_tables.py
"""
import asyncio
import sys
from pathlib import Path

# Allow running the script from the repo root or from scripts/ without the
# backend package being installed / on the path.
BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.base import Base  # noqa: E402
from app.db.models import (  # noqa: E402, F401  (register every table)
    AisPosition,
    Alert,
    Anomaly,
    AppSetting,
    SarScene,
    SpillDetection,
    Vessel,
)
from app.db.session import engine  # noqa: E402

# (The explicit model imports above are redundant - importing app.db.models via
# app.db.session already registers all tables - but they document intent.)


async def create_all() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("OK: all tables present (created if missing).")


if __name__ == "__main__":
    asyncio.run(create_all())
