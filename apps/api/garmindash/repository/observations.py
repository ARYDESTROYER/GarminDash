"""Async DB access for the canonical ``observation`` fact table (ARCHITECTURE §4.2, §5.3).

One **source-agnostic** upsert serves both the Garmin and lab pipelines. Dedup is
anchored on the natural tuple ``(effective_date, user_id, loinc_code,
series_offset)`` with a priority guard (higher/equal ``source_priority`` replaces,
lower is dropped — manual entries are never clobbered by a device re-sync).

The upsert is a **two-step guarded UPDATE-then-INSERT**, not ``ON CONFLICT``:
``observation`` is a Timescale hypertable partitioned on ``effective_time``, and
Timescale requires every unique index to include the partition key — so a unique
arbiter on exactly the 4-column natural tuple *cannot exist*, and column-inference
``ON CONFLICT`` on it fails on the first insert. The natural-tuple invariant is
therefore enforced procedurally here (single-writer, self-hosted app; the write
path is this function only), not declaratively by the schema:

1. ``UPDATE ... WHERE <natural tuple> AND source_priority <= :new_priority``
2. if no row updated: ``INSERT ... WHERE NOT EXISTS(<natural tuple>)``

A pre-existing higher-priority row makes step 1 a no-op and step 2's NOT EXISTS
blocks the insert — the offered point is dropped, exactly matching the old
``DO UPDATE ... WHERE`` guard semantics. Re-imports/replays are no-ops. The
upsert layer only ever sees canonical LOINC+UCUM codes (normalization happens at
the parser edge).

Heavy SQLAlchemy async execution is imported locally inside functions so this
module imports clean for the unit suite; the pure priority decision lives in
:mod:`garmindash.repository.idempotency` and is unit-tested there.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, Any

import structlog

from garmindash.repository.idempotency import resolve_source_priority

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from garmindash.normalize.normalizer import NormalizedPoint

log = structlog.get_logger(__name__)

__all__ = [
    "AGG_FUNCS",
    "upsert_points",
    "get_timeseries",
    "get_today_snapshot",
]

# Allowed aggregation functions for get_timeseries (allowlist — never interpolate
# arbitrary SQL from the caller). ``raw`` returns individual points.
AGG_FUNCS: dict[str, str] = {
    "avg": "avg",
    "min": "min",
    "max": "max",
    "sum": "sum",
    "raw": "raw",
}

# Step 1: priority-guarded UPDATE on the natural tuple. Updating effective_time
# (the partition column) is legal on Timescale — the row migrates chunks.
_UPDATE_SQL = """
UPDATE observation SET
    effective_time  = :effective_time,
    tz_offset_min   = :tz_offset_min,
    metric_id       = :metric_id,
    group_id        = :group_id,
    source          = :source,
    source_priority = :source_priority,
    value_num       = :value_num,
    value_text      = :value_text,
    value_code      = :value_code,
    value_bool      = :value_bool,
    unit            = :unit,
    method          = :method,
    context         = :context,
    raw_ingestion_id = :raw_ingestion_id,
    source_ref      = :source_ref,
    ingested_at     = now()
WHERE effective_date = :effective_date
  AND user_id = :user_id
  AND loinc_code = :loinc_code
  AND series_offset = :series_offset
  AND source_priority <= :source_priority
"""

# Step 2: INSERT only when no row holds the natural tuple (any priority).
_INSERT_SQL = """
INSERT INTO observation (
    effective_time, effective_date, tz_offset_min, user_id, metric_id,
    loinc_code, series_offset, group_id, source, source_priority,
    value_num, value_text, value_code, value_bool, unit, method, context,
    raw_ingestion_id, source_ref
)
SELECT
    :effective_time, :effective_date, :tz_offset_min, :user_id, :metric_id,
    :loinc_code, :series_offset, :group_id, :source, :source_priority,
    :value_num, :value_text, :value_code, :value_bool, :unit, :method, :context,
    :raw_ingestion_id, :source_ref
WHERE NOT EXISTS (
    SELECT 1 FROM observation
    WHERE effective_date = :effective_date
      AND user_id = :user_id
      AND loinc_code = :loinc_code
      AND series_offset = :series_offset
)
"""


def _point_params(
    point: NormalizedPoint,
    *,
    user_id: int,
    metric_id: int,
    raw_ingestion_id: int,
    series_offset: int,
    tz_offset_min: int | None,
    group_id: Any | None,
    method: str | None,
    context: str | None,
    source_ref: str | None,
) -> dict[str, Any]:
    """Build the bind params for one :class:`NormalizedPoint` upsert row."""
    return {
        "effective_time": point.effective_time,
        "effective_date": point.effective_date,
        "tz_offset_min": tz_offset_min,
        "user_id": user_id,
        "metric_id": metric_id,
        "loinc_code": point.loinc_code,
        "series_offset": series_offset,
        "group_id": group_id,
        "source": point.source,
        "source_priority": resolve_source_priority(point.source),
        "value_num": point.value_num,
        "value_text": point.value_text,
        "value_code": None,
        "value_bool": None,
        "unit": point.unit,
        "method": method,
        "context": context,
        "raw_ingestion_id": raw_ingestion_id,
        "source_ref": source_ref,
    }


async def upsert_points(
    session: AsyncSession,
    points: list[NormalizedPoint],
    *,
    user_id: int,
    raw_ingestion_id: int,
    metric_ids: dict[str, int] | None = None,
    series_offset: int = 0,
    tz_offset_min: int | None = None,
    group_id: Any | None = None,
    method: str | None = None,
    context: str | None = None,
    source_ref: str | None = None,
) -> int:
    """Upsert normalized points with the source-agnostic priority guard.

    Returns the number of rows actually written/updated (rows where the priority
    guard blocked the update are counted as 0 by Postgres and thus excluded).

    ``metric_ids`` maps ``metric_key -> metric_definitions surrogate id``; when a
    key is absent the point's ``metric_id`` falls back to ``0`` (the caller is
    responsible for resolving real ids — the fact table's ``metric_id`` is an
    unconstrained surrogate, see db/models.py). Each point already carries
    canonical LOINC+UCUM (normalized at the parser edge).
    """
    from sqlalchemy import text as _text

    metric_ids = metric_ids or {}
    written = 0
    update_stmt = _text(_UPDATE_SQL)
    insert_stmt = _text(_INSERT_SQL)
    for point in points:
        params = _point_params(
            point,
            user_id=user_id,
            metric_id=metric_ids.get(point.metric_key, 0),
            raw_ingestion_id=raw_ingestion_id,
            series_offset=series_offset,
            tz_offset_min=tz_offset_min,
            group_id=group_id,
            method=method,
            context=context,
            source_ref=source_ref,
        )
        result = await session.execute(update_stmt, params)
        if (result.rowcount or 0) > 0:
            written += 1
            continue
        result = await session.execute(insert_stmt, params)
        written += result.rowcount or 0
    log.info(
        "observation.upsert",
        user_id=user_id,
        offered=len(points),
        written=written,
    )
    return written


async def get_timeseries(
    session: AsyncSession,
    *,
    user_id: int,
    loinc_code: str,
    start: datetime | date,
    end: datetime | date,
    agg: str = "avg",
    bucket: str = "1 day",
) -> list[tuple[datetime, float | None]]:
    """Return ``(bucket_time, value)`` points for one LOINC series in a window.

    ``agg`` is one of :data:`AGG_FUNCS`. ``raw`` returns individual observations
    (``effective_time``, ``value_num``); the aggregate variants bucket by
    ``bucket`` (a Postgres/TimescaleDB interval literal, e.g. ``'1 day'``) via
    ``time_bucket`` and apply the aggregate to ``value_num``. Results are ordered
    ascending by time so the frontend can plot directly.
    """
    from sqlalchemy import text as _text

    if agg not in AGG_FUNCS:
        raise ValueError(f"invalid agg {agg!r}; expected one of {sorted(AGG_FUNCS)}")

    params: dict[str, Any] = {
        "user_id": user_id,
        "loinc_code": loinc_code,
        "start": start,
        "end": end,
    }

    if agg == "raw":
        sql = (
            "SELECT effective_time AS t, value_num AS v FROM observation "
            "WHERE user_id = :user_id AND loinc_code = :loinc_code "
            "AND effective_time >= :start AND effective_time <= :end "
            "ORDER BY effective_time ASC"
        )
    else:
        func = AGG_FUNCS[agg]
        params["bucket"] = bucket
        # ``func`` and the time_bucket call come from the fixed allowlist / a bound
        # interval param — no user string is interpolated into SQL.
        sql = (
            f"SELECT time_bucket(CAST(:bucket AS interval), effective_time) AS t, "  # noqa: S608
            f"{func}(value_num) AS v FROM observation "
            "WHERE user_id = :user_id AND loinc_code = :loinc_code "
            "AND effective_time >= :start AND effective_time <= :end "
            "GROUP BY t ORDER BY t ASC"
        )

    result = await session.execute(_text(sql), params)
    return [(r.t, r.v) for r in result]


async def get_today_snapshot(
    session: AsyncSession,
    *,
    user_id: int,
    as_of: date | None = None,
) -> list[dict[str, Any]]:
    """Return the latest observation per LOINC series for ``as_of`` (default today).

    One row per ``loinc_code`` — the most recent by ``effective_time`` — with the
    value, unit, source and official flag, suitable for the ``GET /api/metrics/today``
    snapshot. ``DISTINCT ON`` picks the freshest row per series.
    """
    from sqlalchemy import text as _text

    params: dict[str, Any] = {"user_id": user_id, "as_of": as_of}
    # DISTINCT ON (loinc_code) with matching ORDER BY yields the latest point per
    # series. When as_of is NULL the date filter is skipped (whole-history latest).
    sql = (
        "SELECT DISTINCT ON (loinc_code) "
        "loinc_code, metric_id, effective_time, effective_date, "
        "value_num, value_text, unit, source, source_priority "
        "FROM observation "
        "WHERE user_id = :user_id "
        "AND (CAST(:as_of AS date) IS NULL OR effective_date = CAST(:as_of AS date)) "
        "ORDER BY loinc_code, effective_time DESC"
    )
    result = await session.execute(_text(sql), params)
    return [dict(r._mapping) for r in result]
