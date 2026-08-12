"""Aggregate statistics for GET /api/stats (Task 5.2).

Every number is provable with an equivalent manual SQL query so the values on
the Statistics page can be cross-checked against the database directly.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Alert, Anomaly, SpillDetection

ANOMALIES_WINDOW_DAYS = 14
GRID_ROWS = 4
GRID_COLS = 4
HISTOGRAM_BINS = 10


def build_region_grid(
    bbox: tuple[float, float, float, float],
    rows: int = GRID_ROWS,
    cols: int = GRID_COLS,
) -> list[dict[str, float]]:
    """Split ``(west, south, east, north)`` into a rows x cols cell grid.

    Returns cells with the ``_{r}_{c}`` list in row-major order; each cell
    carries its enclosing ``west, south, east, north`` bounds for a
    ``ST_MakeEnvelope`` intersection test.
    """
    west, south, east, north = (float(x) for x in bbox)
    lat_step = (north - south) / rows
    lon_step = (east - west) / cols
    cells: list[dict[str, float]] = []
    for r in range(rows):
        for c in range(cols):
            s = south + r * lat_step
            n = s + lat_step
            w = west + c * lon_step
            e = w + lon_step
            cell = {"west": w, "south": s, "east": e, "north": n}
            cell["region"] = f"R{r}_C{c}"
            cells.append(cell)
    return cells


def histo_bin_label(index: int, bins: int = HISTOGRAM_BINS) -> str:
    """Human label for a zero-based histogram bin (e.g. the 0.0-0.1 bucket)."""
    width = 1.0 / bins
    lo = round(index * width, 1)
    hi = round((index + 1) * width, 1)
    return f"{lo:.1f}-{hi:.1f}"


async def anomalies_per_day(
    db: AsyncSession, days: int = ANOMALIES_WINDOW_DAYS
) -> list[dict]:
    """Count of anomalies per day over the last ``days`` (zero-filled)."""
    since = datetime.now(UTC) - timedelta(days=days)
    rows = (
        await db.execute(
            select(
                func.date_trunc("day", Anomaly.detected_at).label("day"),
                func.count(Anomaly.id).label("count"),
            )
            .where(Anomaly.detected_at >= since)
            .group_by("day")
            .order_by("day")
        )
    ).all()
    counts = {r.day.date().isoformat(): r.count for r in rows}
    today = datetime.now(UTC).date()
    return [
        {"date": (today - timedelta(days=offset)).isoformat(),
         "count": counts.get((today - timedelta(days=offset)).isoformat(), 0)}
        for offset in range(days - 1, -1, -1)
    ]


async def spills_by_region(db: AsyncSession, bbox) -> list[dict]:
    """Spill detections bucketed into the demo-box region grid (ST_Intersects)."""
    cells = build_region_grid(bbox)
    results: list[dict] = []
    for cell in cells:
        count = await db.scalar(
            select(func.count(SpillDetection.id)).where(
                func.ST_Intersects(
                    SpillDetection.geometry,
                    func.ST_MakeEnvelope(
                        cell["west"], cell["south"], cell["east"], cell["north"],
                        4326,
                    ),
                )
            )
        )
        results.append({"region": cell["region"], "count": int(count or 0)})
    return results


async def confidence_histogram(db: AsyncSession) -> list[dict]:
    """10-bin histogram of spill detection confidence (0..1), zero-filled."""
    rows = (
        await db.execute(
            select(
                func.width_bucket(SpillDetection.confidence, 0.0, 1.0, HISTOGRAM_BINS).label(
                    "bucket"
                ),
                func.count(SpillDetection.id).label("count"),
            )
            .where(SpillDetection.confidence.is_not(None))
            .group_by("bucket")
            .order_by("bucket")
        )
    ).all()
    counts = {int(r.bucket): r.count for r in rows}
    return [
        {"bin": histo_bin_label(i), "count": counts.get(i + 1, 0)}
        for i in range(HISTOGRAM_BINS)
    ]


async def alerts_by_severity(db: AsyncSession) -> list[dict]:
    """Alert counts grouped by severity."""
    rows = (
        await db.execute(
            select(Alert.severity, func.count(Alert.id).label("count")).group_by(
                Alert.severity
            )
        )
    ).all()
    return [{"severity": r.severity, "count": int(r.count)} for r in rows]