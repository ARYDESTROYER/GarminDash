"""SQLAlchemy 2.x declarative base + async engine/session plumbing.

Import-clean without a live database: the engine and session factory are created
lazily on first use, so importing this module (and the ORM models that depend on
it) never touches the network. The async engine speaks to PostgreSQL over
``asyncpg`` using ``settings.DATABASE_URL``.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from sqlalchemy.orm import DeclarativeBase

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import (
        AsyncEngine,
        AsyncSession,
        async_sessionmaker,
    )

try:  # structlog is a core dep in prod; keep base.py import-clean without it.
    import structlog

    log = structlog.get_logger(__name__)
except ModuleNotFoundError:  # pragma: no cover - exercised only in the minimal env
    import logging

    class _StdlibShim:
        """Adapts structlog's ``event, **kw`` calls onto stdlib logging."""

        def __init__(self) -> None:
            self._log = logging.getLogger(__name__)

        def debug(self, event: str, **kw: object) -> None:
            self._log.debug("%s %s", event, kw)

    log = _StdlibShim()

# Default kept in sync with docs (asyncpg driver + service DNS name "timescaledb").
_DEFAULT_DATABASE_URL = "postgresql+asyncpg://garmindash@timescaledb:5432/garmindash"


class Base(DeclarativeBase):
    """Declarative base for every GarminDash ORM model."""


def _resolve_database_url() -> str:
    """Resolve the async DATABASE_URL.

    Prefers ``garmindash.config.settings.DATABASE_URL`` when the config module is
    available, falling back to the ``DATABASE_URL`` env var and finally a sane
    default. Resolution happens lazily so importing this module never requires a
    configured environment.
    """
    try:  # config.py is owned by another module and may not exist yet.
        from garmindash.config import settings  # type: ignore[import-not-found]

        url = getattr(settings, "DATABASE_URL", None)
        if url:
            return str(url)
    except Exception:  # noqa: BLE001 - config absent/misconfigured is non-fatal here
        log.debug("db.config_unavailable", fallback="env/default")

    return os.environ.get("DATABASE_URL", _DEFAULT_DATABASE_URL)


# Lazily-initialised singletons. Kept module-private; access via the getters so
# import order and test collection never trigger engine creation.
_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    """Return the process-wide async engine, creating it on first call."""
    global _engine
    if _engine is None:
        from sqlalchemy.ext.asyncio import create_async_engine

        url = _resolve_database_url()
        _engine = create_async_engine(
            url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
            future=True,
        )
        log.debug("db.engine_created")
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the process-wide async session factory, creating it on first call."""
    global _session_factory
    if _session_factory is None:
        from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


def async_session_factory() -> AsyncSession:
    """Instantiate a new :class:`AsyncSession` (not a context manager).

    Callers own commit/rollback/close. Prefer :func:`get_session` for scoped use.
    """
    return get_session_factory()()


@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    """Async context manager yielding a session with commit/rollback handling.

    Commits on clean exit, rolls back on exception, and always closes.
    """
    session = get_session_factory()()
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def dispose_engine() -> None:
    """Dispose the engine's connection pool (call on application shutdown)."""
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None
