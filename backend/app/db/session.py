"""Async SQLAlchemy engine, session factory, and FastAPI dependency.

The engine connects lazily, so the app boots even before PostgreSQL is
reachable. Table creation is best-effort and never crashes startup.
"""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ..config import settings
from . import models as _models  # noqa: F401  (register every table on Base.metadata)
from .base import Base

engine = create_async_engine(settings.database_url, echo=False, future=True)

SessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields a database session."""
    async with SessionLocal() as session:
        yield session


async def create_all() -> None:
    """Create all tables if the database is reachable. Safe to call at startup.

    Uses ``Base.metadata.create_all`` which is idempotent (existing objects are
    left untouched), so this can run any number of times.
    """
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    except Exception as exc:  # DB not reachable yet - do not crash the app
        print(f"[db] create_all skipped: {exc}")
