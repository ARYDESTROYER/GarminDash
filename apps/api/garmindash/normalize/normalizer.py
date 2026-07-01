"""The shared normalizer (ARCHITECTURE §6.1, BUILD_CONTRACT "Core shared types").

Both the Garmin pipeline and the lab-PDF pipeline funnel through
:func:`normalize_metric`, which resolves a ``metric_key`` against the coverage
:data:`~garmindash.coverage.matrix.MATRIX`, applies any identity-gated UCUM
conversion, and yields a :class:`NormalizedPoint`.

Timestamps are UTC (``effective_time``); the bucketing key is the source's
*local* calendar date (``effective_date``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

import structlog

from garmindash.coverage.matrix import MATRIX
from garmindash.normalize.units import convert

log = structlog.get_logger(__name__)

# valid `source` values (ARCHITECTURE §4.2 / BUILD_CONTRACT).
VALID_SOURCES = frozenset(
    {"gdpr_export", "connect_api", "lab_pdf", "manual"}
)


@dataclass(frozen=True)
class NormalizedPoint:
    """One normalized datum, coded per FHIR R4 + LOINC + UCUM.

    Field set is pinned by BUILD_CONTRACT; do not rename or reorder for the
    downstream repository/upsert layer.
    """

    metric_key: str
    loinc_code: str  # LOINC code, or local code for provisional metrics
    code_system: str
    value_num: float | None
    value_text: str | None
    unit: str | None  # canonical UCUM code
    category: str
    effective_time: datetime  # UTC instant
    effective_date: date  # source-local calendar date (bucketing key)
    source: str  # gdpr_export | connect_api | lab_pdf | manual
    is_official: bool


def normalize_metric(
    metric_key: str,
    *,
    value: float | None = None,
    value_text: str | None = None,
    effective_time: datetime,
    effective_date: date,
    source: str,
    tz_offset_min: int = 0,
) -> NormalizedPoint:
    """Normalize one provider datum into a :class:`NormalizedPoint`.

    Looks up ``metric_key`` in the coverage matrix (raising loudly on an unknown
    key so schema drift never silently drops data), applies the matrix's
    identity-gated UCUM conversion when the incoming value is in the provider's
    ``native_unit``, and stamps the standard code / category / official flag.

    ``tz_offset_min`` is accepted so callers can pass the source's local offset;
    ``effective_date`` is already the source-local calendar date and is used
    verbatim as the bucketing key.
    """
    defn = MATRIX.get(metric_key)
    if defn is None:
        log.error("unknown_metric_key", metric_key=metric_key)
        raise KeyError(
            f"unknown metric_key {metric_key!r}: no coverage-matrix row. "
            "Every emittable metric MUST have a MetricKey member AND a MATRIX "
            "row (see docs/ARCHITECTURE.md §1.5 / test_coverage_matrix)."
        )

    if source not in VALID_SOURCES:
        raise ValueError(
            f"invalid source {source!r}; expected one of {sorted(VALID_SOURCES)}"
        )

    value_num: float | None = None
    if value is not None:
        value_num = float(value)
        # apply the matrix conversion (native provider unit -> canonical UCUM).
        if defn.conversion is not None and defn.native_unit is not None:
            value_num = convert(
                value_num,
                metric_key=metric_key,
                from_unit=defn.native_unit,
                to_unit=defn.ucum_code,
            )

    return NormalizedPoint(
        metric_key=defn.metric_key,
        loinc_code=defn.code,
        code_system=defn.code_system,
        value_num=value_num,
        value_text=value_text,
        unit=defn.ucum_code,
        category=defn.category,
        effective_time=effective_time,
        effective_date=effective_date,
        source=source,
        is_official=defn.is_official,
    )
