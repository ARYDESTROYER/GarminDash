"""Seed ``metric_definitions`` from the in-code coverage matrix (ARCHITECTURE §4.1).

The coverage matrix in :mod:`garmindash.coverage.matrix` is the single source of
coding truth; the ``metric_definitions`` table is its queryable mirror (Grafana
joins it, the UI reads display/provisional badges from it). This module makes
the mirror real: an idempotent upsert of every matrix row, safe to run on every
deploy (``python -m garmindash.db.seed`` after ``alembic upgrade head``).

Import-clean for units: SQLAlchemy is imported inside functions; the row-shaping
is PURE and unit-testable without a database.
"""

from __future__ import annotations

import json
from typing import Any

import structlog

from garmindash.coverage.matrix import MATRIX

log = structlog.get_logger(__name__)

_UPSERT_METRIC_SQL = """
INSERT INTO metric_definitions (
    metric_key, code_system, code, is_official, display, ucum_code,
    ucum_display, fhir_value_type, category, native_unit, conversion,
    crosswalk_note, loinc_version
) VALUES (
    :metric_key, :code_system, :code, :is_official, :display, :ucum_code,
    :ucum_display, :fhir_value_type, :category, :native_unit,
    CAST(:conversion AS jsonb), :crosswalk_note, :loinc_version
)
ON CONFLICT (metric_key) DO UPDATE SET
    code_system    = EXCLUDED.code_system,
    code           = EXCLUDED.code,
    is_official    = EXCLUDED.is_official,
    display        = EXCLUDED.display,
    ucum_code      = EXCLUDED.ucum_code,
    ucum_display   = EXCLUDED.ucum_display,
    fhir_value_type = EXCLUDED.fhir_value_type,
    category       = EXCLUDED.category,
    native_unit    = EXCLUDED.native_unit,
    conversion     = EXCLUDED.conversion,
    crosswalk_note = EXCLUDED.crosswalk_note,
    loinc_version  = EXCLUDED.loinc_version
"""


def metric_definition_rows() -> list[dict[str, Any]]:
    """Shape every matrix row for the ``metric_definitions`` upsert (PURE).

    ``ucum_code`` is NOT NULL in the schema while text/coded-valued metrics have
    no unit in the matrix — those seed as UCUM ``"1"`` (unity/dimensionless),
    the standard UCUM spelling for unitless quantities.
    """
    rows: list[dict[str, Any]] = []
    for defn in MATRIX.values():
        rows.append(
            {
                "metric_key": defn.metric_key,
                "code_system": defn.code_system,
                "code": defn.code,
                "is_official": defn.is_official,
                "display": defn.display,
                "ucum_code": defn.ucum_code or "1",
                "ucum_display": defn.ucum_display or "1",
                "fhir_value_type": defn.fhir_value_type,
                "category": defn.category,
                "native_unit": defn.native_unit,
                "conversion": None if defn.conversion is None else json.dumps(defn.conversion),
                "crosswalk_note": defn.crosswalk_note,
                "loinc_version": defn.loinc_version,
            }
        )
    return rows


async def seed_metric_definitions(session: Any) -> int:
    """Upsert every coverage-matrix row into ``metric_definitions``; returns count."""
    from sqlalchemy import text as _text

    stmt = _text(_UPSERT_METRIC_SQL)
    rows = metric_definition_rows()
    for row in rows:
        await session.execute(stmt, row)
    log.info("metric_definitions.seeded", count=len(rows))
    return len(rows)


async def _main() -> None:  # pragma: no cover - deploy-time CLI
    from garmindash.db.base import get_session

    async with get_session() as session:
        count = await seed_metric_definitions(session)
        await session.commit()
    log.info("seed_complete", metric_definitions=count)


if __name__ == "__main__":  # pragma: no cover - deploy-time CLI
    import asyncio

    asyncio.run(_main())
