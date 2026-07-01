"""Alembic environment — async-aware, TimescaleDB-safe.

Resolves the DATABASE_URL at runtime (config.settings → DATABASE_URL env var),
targets ``Base.metadata`` for autogenerate, and installs an ``include_object``
filter that suppresses TimescaleDB's auto-created internal objects (chunk tables,
the automatic time index it adds to hypertables, continuous-aggregate views) so
``alembic revision --autogenerate`` never proposes dropping Timescale-managed DDL
(ARCHITECTURE.md §4).
"""

from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

# Import the models module so every table is registered on Base.metadata.
from garmindash.db import models as _models  # noqa: F401
from garmindash.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# TimescaleDB creates internal schemas/objects the ORM does not know about.
# Autogenerate must ignore them, and must NOT try to drop the time index Timescale
# adds to a hypertable, nor the continuous-aggregate views/materialized hypertables.
_TIMESCALE_SCHEMAS = {
    "_timescaledb_internal",
    "_timescaledb_catalog",
    "_timescaledb_config",
    "_timescaledb_cache",
    "timescaledb_information",
    "timescaledb_experimental",
}


def _resolve_database_url() -> str:
    try:
        from garmindash.config import settings  # type: ignore[import-not-found]

        url = getattr(settings, "DATABASE_URL", None)
        if url:
            return str(url)
    except Exception:  # noqa: BLE001 - config module may be absent
        pass
    url = os.environ.get("DATABASE_URL")
    if url:
        return url
    # Last-resort default mirrors garmindash.db.base.
    return "postgresql+asyncpg://garmindash@timescaledb:5432/garmindash"


def include_object(
    obj: object,
    name: str | None,
    type_: str,
    reflected: bool,
    compare_to: object,
) -> bool:
    """Filter out TimescaleDB-managed objects from autogenerate.

    - Skip anything in a Timescale-internal schema.
    - Skip the auto time index Timescale adds to hypertables (``*_effective_time_idx``
      / ``ts_*``) so a later autogenerate never proposes dropping it.
    - Skip continuous-aggregate materialized-hypertable/view artefacts.
    """
    schema = getattr(obj, "schema", None)
    if schema in _TIMESCALE_SCHEMAS:
        return False

    if type_ == "index" and name is not None:
        lowered = name.lower()
        if lowered.endswith("_effective_time_idx") or lowered.startswith("ts_"):
            # Timescale's auto time-dimension index — never manage via Alembic.
            return False

    # Skip Timescale-internal tables (chunk/materialization hypertables start "_").
    return not (type_ == "table" and name is not None and name.startswith("_"))


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (emit SQL to stdout)."""
    context.configure(
        url=_resolve_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        include_object=include_object,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        include_object=include_object,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode against an async engine."""
    configuration = config.get_section(config.config_ini_section) or {}
    configuration["sqlalchemy.url"] = _resolve_database_url()
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(_do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
