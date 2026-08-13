"""Oil Spill Guardian - FastAPI application entry point.

Run locally with:  uvicorn app.main:app --reload
Docs at:           http://localhost:8000/docs
"""
import asyncio
import logging
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException as FastAPIHTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import settings
from .routers import (
    alerts,
    anomalies,
    auth,
    drift,
    eumetsat,
    forecast,
    health,
    imagery,
    scenes,
    spills,
    stats,
    vessels,
    ws,
)
from .core.logging import configure_logging
from .db import create_all
from .routers import settings as settings_router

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


app = FastAPI(title=settings.app_name, lifespan=lifespan)

# JSON logs to stdout (Task 5.1) + structlog for anything that wraps it.
configure_logging()
structlog.configure(
    processors=[
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ]
)

# CORS - allow the configured dev frontends to call this API (Task 5.1).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global error contract (Task 5.1): every failure is {"error": {code, message}}.
def _error_body(status_code: int, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": f"http_{status_code}", "message": message}},
    )


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return _error_body(exc.status_code, str(exc.detail))


@app.exception_handler(FastAPIHTTPException)
async def fastapi_http_error_handler(
    request: Request, exc: FastAPIHTTPException
) -> JSONResponse:
    return _error_body(exc.status_code, str(exc.detail))


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logging.getLogger("app.main").exception("unhandled error", exc_info=exc)
    return _error_body(500, "internal server error")


app.include_router(health.router)
app.include_router(imagery.router)
app.include_router(scenes.router)
app.include_router(alerts.router)
app.include_router(anomalies.router)
app.include_router(eumetsat.router)
app.include_router(ws.router)
app.include_router(auth.router)
app.include_router(settings_router.router)
app.include_router(spills.router)
app.include_router(vessels.router)
app.include_router(stats.router)

@app.get("/")
async def root() -> dict[str, str]:
    return {"status": "ok"}
