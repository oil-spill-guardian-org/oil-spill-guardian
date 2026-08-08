"""Oil Spill Guardian - FastAPI application entry point.

Run locally with:  uvicorn app.main:app --reload
Docs at:           http://localhost:8000/docs
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import create_all
from .routers import health, scenes


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Best-effort table creation; DB is optional at boot time.
    await create_all()
    yield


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
app.include_router(scenes.router)


@app.get("/")
async def root() -> dict[str, str]:
    return {"status": "ok"}

