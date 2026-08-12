"""Oil Spill Guardian - FastAPI application entry point.

Run locally with:  uvicorn app.main:app --reload
Docs at:           http://localhost:8000/docs
"""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .routers import alerts, anomalies, auth, drift, eumetsat, forecast, health, imagery, scenes, ws
from .services.ais_ingestor import AisIngestor, retention_loop
from .services.anomaly_detector import anomaly_loop
from .services.correlation import correlation_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Best-effort table creation; DB is optional at boot time.
    await create_all()

    # Live feed: upsert AIS messages while pruning history - concurrently.
    # In replay mode (REPLAY=1) the Task 7.1 script owns the feed, so the
    # ingestor and retention job are not started here.
    tasks: list[asyncio.Task] = []

    # Start anomaly detection loop
    anomaly_task = asyncio.create_task(anomaly_loop())
    tasks.append(anomaly_task)

    # Start correlation loop
    corr_task = asyncio.create_task(correlation_loop())
    tasks.append(corr_task)

    yield

    # Cleanup
    for task in tasks:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
