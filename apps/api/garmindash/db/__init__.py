"""Database layer: SQLAlchemy 2.x declarative base, async engine/session, ORM models.

TimescaleDB/pgvector specifics (hypertables, continuous aggregates, columnstore,
HNSW vector index) live in Alembic migrations, never in the ORM, so these models
import cleanly on Python 3.11 with only ``sqlalchemy`` installed.
"""

from __future__ import annotations

from garmindash.db.base import (
    Base,
    async_session_factory,
    get_engine,
    get_session,
    get_session_factory,
)

__all__ = [
    "Base",
    "async_session_factory",
    "get_engine",
    "get_session",
    "get_session_factory",
]
