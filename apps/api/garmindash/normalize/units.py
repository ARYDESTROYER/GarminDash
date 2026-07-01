"""UCUM unit conversion for the normalizer boundary.

Conversions are gated behind *metric identity* (LOINC/local code via the
coverage matrix), never a generic mmHg-to-anything table (ARCHITECTURE §7.4).
The matrix stores a ``conversion`` dict on rows whose native (provider) unit
differs from the canonical UCUM unit, e.g. glucose::

    {"to_ucum": "mmol/L", "factor": 0.0555}

meaning ``value_native * factor == value_canonical`` (mg/dL -> mmol/L).

We also expose the small set of explicit clinical converters (glucose,
cholesterol, creatinine, ...) so callers can round-trip between conventional
and SI units without going through the matrix.
"""

from __future__ import annotations

import structlog

from garmindash.coverage.matrix import MATRIX, MetricDefinition

log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Explicit, identity-gated clinical conversion factors.
# factor == value_conventional -> value_SI multiplier (native * factor == SI).
# ---------------------------------------------------------------------------
# key: (from_unit, to_unit, family) -> factor  (value_from * factor == value_to)
_CLINICAL_FACTORS: dict[tuple[str, str, str], float] = {
    # glucose mg/dL <-> mmol/L
    ("mg/dL", "mmol/L", "glucose"): 0.0555,
    # cholesterol family mg/dL <-> mmol/L
    ("mg/dL", "mmol/L", "cholesterol"): 0.0259,
    # triglycerides mg/dL <-> mmol/L
    ("mg/dL", "mmol/L", "triglycerides"): 0.0113,
    # creatinine mg/dL <-> umol/L
    ("mg/dL", "umol/L", "creatinine"): 88.42,
}

# analyte-family lookup for the explicit converters keyed on metric_key.
_ANALYTE_FAMILY: dict[str, str] = {
    "lab.glucose": "glucose",
    "lab.total_cholesterol": "cholesterol",
    "lab.hdl": "cholesterol",
    "lab.ldl_calc": "cholesterol",
    "lab.triglycerides": "triglycerides",
    "lab.creatinine": "creatinine",
}


def _matrix_conversion(defn: MetricDefinition) -> dict | None:
    """Return the matrix ``conversion`` dict for a definition, if any."""
    return defn.conversion


def is_convertible(
    *,
    metric_key: str | None = None,
    from_unit: str | None = None,
    to_unit: str | None = None,
) -> bool:
    """True if a conversion is defined for this metric / unit pair.

    Prefers the metric's matrix ``conversion`` row; falls back to the explicit
    clinical family table when a ``from_unit``/``to_unit`` pair is given.
    """
    if metric_key is not None:
        defn = MATRIX.get(metric_key)
        if defn is not None:
            conv = _matrix_conversion(defn)
            if conv is not None:
                # native_unit -> ucum_code is the defined conversion.
                if from_unit is None or from_unit == defn.native_unit:
                    return True
                if to_unit is not None and to_unit == conv.get("to_ucum"):
                    return True
        family = _ANALYTE_FAMILY.get(metric_key)
        if family is not None and from_unit is not None and to_unit is not None:
            return _clinical_factor(from_unit, to_unit, family) is not None
    if from_unit is not None and to_unit is not None:
        # try every family
        for family in set(_ANALYTE_FAMILY.values()):
            if _clinical_factor(from_unit, to_unit, family) is not None:
                return True
    return False


def _clinical_factor(from_unit: str, to_unit: str, family: str) -> float | None:
    """Return factor s.t. ``value_from * factor == value_to`` for a family."""
    fwd = _CLINICAL_FACTORS.get((from_unit, to_unit, family))
    if fwd is not None:
        return fwd
    rev = _CLINICAL_FACTORS.get((to_unit, from_unit, family))
    if rev is not None:
        return 1.0 / rev
    if from_unit == to_unit:
        return 1.0
    return None


def convert(
    value: float,
    *,
    metric_key: str | None = None,
    from_unit: str | None = None,
    to_unit: str | None = None,
) -> float:
    """Convert ``value`` to the canonical UCUM unit for ``metric_key``.

    Resolution order:

    1. If ``metric_key`` resolves to a matrix row with a ``conversion`` dict and
       ``from_unit`` is the row's ``native_unit`` (or ``None``), apply that
       identity-gated conversion (native -> canonical UCUM).
    2. Otherwise, if an explicit clinical family covers ``(from_unit, to_unit)``
       for the metric, apply that factor.
    3. If ``from_unit == to_unit`` (or both are ``None``), return ``value``.

    Raises ``ValueError`` for an unknown / ungated conversion request so bad
    units surface loudly rather than silently passing through.
    """
    if metric_key is not None:
        defn = MATRIX.get(metric_key)
        if defn is not None:
            conv = _matrix_conversion(defn)
            if conv is not None:
                native = defn.native_unit
                target = conv.get("to_ucum")
                factor = conv.get("factor")
                # native provider unit -> canonical UCUM (matrix ucum_code)
                if factor is not None and (from_unit is None or from_unit == native):
                    if to_unit is None or to_unit == defn.ucum_code or to_unit == target:
                        return value * float(factor)
                    # asked for the reverse (canonical -> native)
                    if to_unit == native:
                        return value / float(factor)
            # explicit clinical family fallback (identity-gated on metric_key)
            family = _ANALYTE_FAMILY.get(metric_key)
            if family is not None and from_unit is not None and to_unit is not None:
                f = _clinical_factor(from_unit, to_unit, family)
                if f is not None:
                    return value * f

    if from_unit is not None and to_unit is not None:
        if from_unit == to_unit:
            return value
        for family in set(_ANALYTE_FAMILY.values()):
            f = _clinical_factor(from_unit, to_unit, family)
            if f is not None:
                return value * f

    if from_unit is None and to_unit is None:
        return value
    if from_unit == to_unit:
        return value

    log.warning(
        "unconvertible_unit",
        metric_key=metric_key,
        from_unit=from_unit,
        to_unit=to_unit,
    )
    raise ValueError(
        f"no gated conversion for metric_key={metric_key!r} "
        f"from_unit={from_unit!r} to_unit={to_unit!r}"
    )
