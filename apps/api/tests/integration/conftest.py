"""Integration fixtures: a session-scoped TimescaleDB container + per-test rollback.

Boots ``timescale/timescaledb-ha`` once per session, enables the ``timescaledb`` and
``vector`` extensions, creates the schema from the ORM metadata, and yields an async
SQLAlchemy session wrapped in a transaction that is **rolled back after every test**
(fast isolation without re-truncating).

All heavy deps (``testcontainers``, ``asyncpg``, the async SQLAlchemy engine) are
imported **lazily inside the fixtures** so merely collecting this package never
imports them — the pure-unit suite (which does not select ``integration``) stays clean.

Skips gracefully (rather than erroring) when docker/testcontainers are unavailable.
"""

from __future__ import annotations

import pytest
import pytest_asyncio

# Image pinned per ARCHITECTURE.md §2 tech-stack table.
_IMAGE = "timescale/timescaledb-ha:pg17.10-ts2.28.1-oss"

# The named unique index the observation upsert's column-inference ON CONFLICT
# targets. In prod this is created by the Alembic migration; here we create it
# directly on the ORM-generated table so the priority-guarded upsert has a
# conflict arbiter. (series_offset uses the non-NULL sentinel 0 for daily rows.)
_OBSERVATION_UNIQUE_DDL = (
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_observation_dedup "
    "ON observation (effective_date, user_id, loinc_code, series_offset)"
)


@pytest.fixture(scope="session")
def _pg_container():
    """Start (session-scoped) a TimescaleDB container, or skip if unavailable."""
    try:
        from testcontainers.postgres import PostgresContainer
    except Exception as exc:  # noqa: BLE001 - missing extra -> skip, not error
        pytest.skip(f"testcontainers not available: {exc}")

    try:
        container = PostgresContainer(
            _IMAGE,
            username="garmindash",
            password="garmindash",
            dbname="garmindash",
            driver="asyncpg",
        )
        container.start()
    except Exception as exc:  # noqa: BLE001 - docker not running -> skip
        pytest.skip(f"could not start TimescaleDB container (docker down?): {exc}")

    try:
        yield container
    finally:
        container.stop()


@pytest.fixture(scope="session")
def async_db_url(_pg_container) -> str:
    """Return the asyncpg SQLAlchemy URL for the running container."""
    url = _pg_container.get_connection_url()
    # testcontainers may hand back a psycopg URL; force the asyncpg driver.
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if "+psycopg2" in url:
        url = url.replace("+psycopg2", "+asyncpg")
    return url


@pytest_asyncio.fixture(scope="session")
async def _engine(async_db_url):
    """Session-scoped async engine + one-time schema/extension bootstrap."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from garmindash.db import models  # noqa: F401 - registers all tables on Base.metadata
    from garmindash.db.base import Base

    engine = create_async_engine(async_db_url, future=True)

    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        # Plain relational schema from the ORM (no hypertable partitioning needed
        # for correctness tests of the repository logic).
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(text(_OBSERVATION_UNIQUE_DDL))

    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def session(_engine):
    """Per-test :class:`AsyncSession` bound to a transaction rolled back on teardown."""
    from sqlalchemy.ext.asyncio import AsyncSession

    conn = await _engine.connect()
    trans = await conn.begin()
    sess = AsyncSession(bind=conn, expire_on_commit=False)
    try:
        yield sess
    finally:
        await sess.close()
        await trans.rollback()
        await conn.close()


@pytest_asyncio.fixture
async def raw_ingestion_id(session) -> int:
    """Insert a raw_payloads provenance row and return its id (FK for observations)."""
    import os

    from sqlalchemy import text

    result = await session.execute(
        text(
            "INSERT INTO raw_payloads (content_hash, source) "
            "VALUES (:h, 'connect_api') RETURNING id"
        ),
        {"h": os.urandom(32)},
    )
    return result.scalar_one()
