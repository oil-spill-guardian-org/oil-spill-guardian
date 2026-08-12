"""Oil Spill Guardian - FastAPI application entry point.

Run locally with:  uvicorn app.main:app --reload
Docs at:           http://localhost:8000/docs
"""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import create_all
from .routers import alerts, anomalies, drift, eumetsat, forecast, health, imagery, scenes, ws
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
    if not settings.replay:
        ingestor = AisIngestor()
        tasks.append(asyncio.create_task(ingestor.run(), name="ais-ingestor"))
        tasks.append(asyncio.create_task(retention_loop(), name="ais-retention"))
    # Anomaly engine: scan the last 30 min of positions every 60s. Kept running
    # even in replay mode so the demo shows live detections.
    tasks.append(asyncio.create_task(anomaly_loop(), name="anomaly-detector"))
    # Fusion (Task 4.1): fuse unprocessed anomalies with SAR spills and raise
    # alerts once their confidence clears the cutoff. Idempotent -> safe overlap.
    tasks.append(asyncio.create_task(correlation_loop(), name="fusion-correlation"))
    yield
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title=settings.app_name, lifespan=lifespan)

# CORS - allow the Vite frontend to call this API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(imagery.router)
app.include_router(scenes.router)
app.include_router(alerts.router)
app.include_router(anomalies.router)
app.include_router(drift.router)
app.include_router(forecast.router)
app.include_router(eumetsat.router)
app.include_router(ws.router)

@app.get("/")
async def root() -> dict[str, str]:
    return {"status": "ok"}

