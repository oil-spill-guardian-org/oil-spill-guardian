"""Database layer for Oil Spill Guardian.

Re-exports the shared engine, session factory, declarative base and helper
functions from their dedicated modules so callers keep a single import point.
"""
from .base import Base
from .session import SessionLocal, create_all, engine, get_db

__all__ = [
    "Base",
    "SessionLocal",
    "create_all",
    "engine",
    "get_db",
]
