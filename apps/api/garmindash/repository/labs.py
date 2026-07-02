"""Async DB access for the relational ``lab_results`` mirror (ARCHITECTURE §4.5, §7.4, §7.5).

Fast trend queries live here alongside the FHIR JSONB source of truth. Two
invariants from the architecture are enforced at *this* layer, not just the UI:

* **Dedup / idempotency** via ``UNIQUE (ingest_key, collected_at)`` +
  ``ON CONFLICT (ingest_key, collected_at)``. ``lab_results`` is a hypertable
  partitioned on ``collected_at``, so the partition column MUST be part of the
  unique index (see ``uq_lab_results_ingest_key`` in alembic 0001) and therefore
  of the conflict arbiter. The key is computed by the single canonical
  implementation :func:`garmindash.repository.idempotency.lab_ingest_key`
  (``ingest.labs.pipeline.dedup_key`` delegates to it). Re-ingesting the same
  analyte is a no-op / controlled update, never a duplicate row.
* **Trend safety** — trend/aggregate reads filter
  ``verification_status IN ('final','amended','corrected')`` so unverified
  (preliminary / cancelled / entered-in-error) values never move a trendline.

The status lifecycle (:func:`set_status`) keys the verification workflow (§7.5):
``preliminary -> final`` (approve), ``final -> amended`` (edit, sub-code
``corrected``), ``* -> entered-in-error`` (soft reject, never hard-delete).

Heavy async execution is imported locally so the module imports clean for units.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

log = structlog.get_logger(__name__)

__all__ = [
    "TREND_STATUSES",
    "VALID_STATUSES",
    "upsert_lab_results",
    "upsert_report",
    "list_labs",
    "set_status",
    "get_lab_trend",
]

# Verification statuses that are safe to plot on a trendline (§7.5 invariant).
TREND_STATUSES: frozenset[str] = frozenset({"final", "amended", "corrected"})

# The full set of statuses the lifecycle may transition through.
VALID_STATUSES: frozenset[str] = frozenset(
    {"preliminary", "final", "amended", "corrected", "cancelled", "entered-in-error"}
)

_LAB_COLUMNS = (
    "collected_at",
    "user_id",
    "analyte_code",
    "analyte_system",
    "value_num",
    "value_text",
    "unit",
    "reference_low",
    "reference_high",
    "reference_text",
    "interpretation_flag",
    "specimen",
    "verification_status",
    "gd_confidence",
    "gd_confidence_signals",
    "source_report_id",
    "fhir_resource_id",
    "ingest_key",
)


def _lab_value_expr(col: str) -> str:
    """Bind expression for a lab column (JSONB cols cast from JSON text)."""
    if col == "gd_confidence_signals":
        return f"CAST(:{col} AS jsonb)"
    return f":{col}"


_UPSERT_LAB_SQL = f"""
INSERT INTO lab_results ({", ".join(_LAB_COLUMNS)})
VALUES ({", ".join(_lab_value_expr(c) for c in _LAB_COLUMNS)})
ON CONFLICT (ingest_key, collected_at) DO UPDATE SET
    value_num           = EXCLUDED.value_num,
    value_text          = EXCLUDED.value_text,
    unit                = EXCLUDED.unit,
    reference_low       = EXCLUDED.reference_low,
    reference_high      = EXCLUDED.reference_high,
    reference_text      = EXCLUDED.reference_text,
    interpretation_flag = EXCLUDED.interpretation_flag,
    specimen            = EXCLUDED.specimen,
    gd_confidence       = EXCLUDED.gd_confidence,
    gd_confidence_signals = EXCLUDED.gd_confidence_signals,
    source_report_id    = EXCLUDED.source_report_id,
    fhir_resource_id    = EXCLUDED.fhir_resource_id
RETURNING id
"""  # noqa: S608 - column list is a fixed module constant, not user input


def _lab_params(row: dict[str, Any]) -> dict[str, Any]:
    """Project a caller row onto the fixed lab column set (defaulting absent cols)."""
    params: dict[str, Any] = {c: row.get(c) for c in _LAB_COLUMNS}
    params["analyte_system"] = row.get("analyte_system") or "http://loinc.org"
    params["verification_status"] = row.get("verification_status") or "preliminary"
    if params["ingest_key"] is None:
        raise ValueError("lab row requires an ingest_key (dedup anchor)")
    # JSONB column: bind as JSON text for the CAST(... AS jsonb) placeholder.
    signals = params.get("gd_confidence_signals")
    params["gd_confidence_signals"] = None if signals is None else json.dumps(signals)
    return params


async def upsert_lab_results(session: AsyncSession, rows: list[dict[str, Any]]) -> list[int]:
    """Insert/update lab analyte rows, deduped on ``(ingest_key, collected_at)``.

    Returns the list of affected row ids (in input order). ``ON CONFLICT
    (ingest_key, collected_at)`` — the exact arbiter of the migration's
    ``uq_lab_results_ingest_key`` unique index (the hypertable partition column
    must participate) — makes re-ingest idempotent; ``verification_status`` is
    *not* overwritten on conflict so a human's verification decision is never
    clobbered by a re-parse.
    """
    from sqlalchemy import text as _text

    stmt = _text(_UPSERT_LAB_SQL)
    ids: list[int] = []
    for row in rows:
        result = await session.execute(stmt, _lab_params(row))
        rid = result.scalar_one_or_none()
        if rid is not None:
            ids.append(rid)
    log.info("lab.upsert", offered=len(rows), affected=len(ids))
    return ids


_UPSERT_REPORT_SQL = """
INSERT INTO reports (user_id, source_pdf_hash, lab_name, vendor, report_date,
                     extracted_text, page_count)
VALUES (:user_id, :source_pdf_hash, :lab_name, :vendor, :report_date,
        :extracted_text, :page_count)
ON CONFLICT (source_pdf_hash) DO UPDATE SET
    lab_name       = COALESCE(EXCLUDED.lab_name, reports.lab_name),
    vendor         = COALESCE(EXCLUDED.vendor, reports.vendor),
    report_date    = COALESCE(EXCLUDED.report_date, reports.report_date),
    extracted_text = COALESCE(EXCLUDED.extracted_text, reports.extracted_text),
    page_count     = COALESCE(EXCLUDED.page_count, reports.page_count)
RETURNING id
"""


async def upsert_report(
    session: AsyncSession,
    *,
    user_id: int,
    source_pdf_hash: str,
    lab_name: str | None = None,
    vendor: str | None = None,
    report_date: Any = None,
    extracted_text: str | None = None,
    page_count: int | None = None,
) -> int:
    """Insert/refresh one PDF-provenance row (§4.6), keyed on the file hash.

    Re-uploading the same PDF updates metadata in place and returns the same
    ``reports.id``, so ``lab_results.source_report_id`` stays stable.
    """
    from sqlalchemy import text as _text

    result = await session.execute(
        _text(_UPSERT_REPORT_SQL),
        {
            "user_id": user_id,
            "source_pdf_hash": source_pdf_hash,
            "lab_name": lab_name,
            "vendor": vendor,
            "report_date": report_date,
            "extracted_text": extracted_text,
            "page_count": page_count,
        },
    )
    report_id = int(result.scalar_one())
    log.info("lab.report_upsert", report_id=report_id, source_pdf_hash=source_pdf_hash[:12])
    return report_id


async def list_labs(
    session: AsyncSession,
    *,
    user_id: int,
    panel: str | None = None,
    status: str | None = None,
    analyte_codes: list[str] | None = None,
) -> list[dict[str, Any]]:
    """List lab results with optional ``panel`` / ``status`` / analyte filters.

    ``panel`` filters by ``specimen`` label (the panel/specimen grouping);
    ``status`` filters ``verification_status`` exactly; ``analyte_codes`` restricts
    to specific LOINC codes. Ordered newest-first by ``collected_at``.
    """
    from sqlalchemy import text as _text

    clauses = ["user_id = :user_id"]
    params: dict[str, Any] = {"user_id": user_id}
    if panel is not None:
        clauses.append("specimen = :panel")
        params["panel"] = panel
    if status is not None:
        clauses.append("verification_status = :status")
        params["status"] = status
    if analyte_codes:
        clauses.append("analyte_code = ANY(:analyte_codes)")
        params["analyte_codes"] = list(analyte_codes)

    sql = (
        "SELECT id, collected_at, user_id, analyte_code, analyte_system, "
        "value_num, value_text, unit, reference_low, reference_high, "
        "reference_text, interpretation_flag, specimen, verification_status, "
        "gd_confidence, gd_confidence_signals, source_report_id, fhir_resource_id "
        "FROM lab_results WHERE " + " AND ".join(clauses) + " "  # noqa: S608 - clauses are fixed literals
        "ORDER BY collected_at DESC, analyte_code ASC"
    )
    result = await session.execute(_text(sql), params)
    return [dict(r._mapping) for r in result]


async def set_status(
    session: AsyncSession,
    lab_id: int,
    status: str,
    *,
    value_num: float | None = None,
    unit: str | None = None,
    interpretation_flag: str | None = None,
    fhir_resource_id: str | None = None,
) -> bool:
    """Transition a lab row's ``verification_status`` (verification workflow §7.5).

    Optionally corrects ``value_num`` / ``unit`` / ``interpretation_flag`` in the
    same statement (used when a human edits a value on approval → ``amended``).
    Returns ``True`` if a row was updated. Raises ``ValueError`` on an unknown
    status so a typo can never wedge a row into an unfilterable state.
    """
    from sqlalchemy import text as _text

    if status not in VALID_STATUSES:
        raise ValueError(f"invalid status {status!r}; expected one of {sorted(VALID_STATUSES)}")

    sets = ["verification_status = :status"]
    params: dict[str, Any] = {"status": status, "lab_id": lab_id}
    if value_num is not None:
        sets.append("value_num = :value_num")
        params["value_num"] = value_num
    if unit is not None:
        sets.append("unit = :unit")
        params["unit"] = unit
    if interpretation_flag is not None:
        sets.append("interpretation_flag = :interpretation_flag")
        params["interpretation_flag"] = interpretation_flag
    if fhir_resource_id is not None:
        sets.append("fhir_resource_id = :fhir_resource_id")
        params["fhir_resource_id"] = fhir_resource_id

    sql = "UPDATE lab_results SET " + ", ".join(sets) + " WHERE id = :lab_id"  # noqa: S608
    result = await session.execute(_text(sql), params)
    updated = (result.rowcount or 0) > 0
    log.info("lab.set_status", lab_id=lab_id, status=status, updated=updated)
    return updated


async def get_lab_trend(
    session: AsyncSession,
    *,
    user_id: int,
    analyte_code: str,
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return the verified trend series for one analyte (trend-safety filter applied).

    Filters ``verification_status IN ('final','amended','corrected')`` at the DB
    layer so preliminary / cancelled / entered-in-error values never appear on a
    trendline. Ordered ascending by ``collected_at``.
    """
    from sqlalchemy import text as _text

    clauses = [
        "user_id = :user_id",
        "analyte_code = :analyte_code",
        "verification_status = ANY(:trend_statuses)",
    ]
    params: dict[str, Any] = {
        "user_id": user_id,
        "analyte_code": analyte_code,
        "trend_statuses": sorted(TREND_STATUSES),
    }
    if start is not None:
        clauses.append("collected_at >= :start")
        params["start"] = start
    if end is not None:
        clauses.append("collected_at <= :end")
        params["end"] = end

    sql = (
        "SELECT collected_at, value_num, unit, interpretation_flag, "
        "verification_status FROM lab_results "
        "WHERE " + " AND ".join(clauses) + " "  # noqa: S608 - fixed literal clauses
        "ORDER BY collected_at ASC"
    )
    result = await session.execute(_text(sql), params)
    return [dict(r._mapping) for r in result]
