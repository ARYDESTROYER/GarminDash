"""Seeder row-shaping: every matrix row satisfies the metric_definitions schema."""

from __future__ import annotations

import json

from garmindash.coverage.matrix import MATRIX
from garmindash.db.seed import metric_definition_rows

# Columns that are NOT NULL in alembic 0001 / db.models.MetricDefinitionRow.
_NOT_NULL = (
    "metric_key",
    "code_system",
    "code",
    "is_official",
    "display",
    "ucum_code",
    "ucum_display",
    "fhir_value_type",
    "category",
    "loinc_version",
)


def test_one_row_per_matrix_entry() -> None:
    rows = metric_definition_rows()
    assert len(rows) == len(MATRIX)
    assert {r["metric_key"] for r in rows} == set(MATRIX.keys())


def test_not_null_columns_always_populated() -> None:
    for row in metric_definition_rows():
        for col in _NOT_NULL:
            assert row[col] is not None and row[col] != "" or row[col] is False, (
                f"{row['metric_key']}: column {col} would violate NOT NULL"
            )


def test_unitless_metrics_seed_as_ucum_unity() -> None:
    rows = {r["metric_key"]: r for r in metric_definition_rows()}
    unitless = [k for k, d in MATRIX.items() if d.ucum_code is None]
    for key in unitless:
        assert rows[key]["ucum_code"] == "1"


def test_conversion_serialized_as_json_text() -> None:
    for row in metric_definition_rows():
        conv = row["conversion"]
        if conv is not None:
            assert isinstance(conv, str)
            json.loads(conv)  # must be valid JSON for the CAST(... AS jsonb)
