"""Reference Change Value (RCV) for serial lab results.

RCV answers "did the last change matter" for a single analyte compared against
the same person's previous same-assay result. Per design/analytics.md the DEFAULT
is the asymmetric log-normal RCV; the symmetric Fraser-Harris form is only used
when the analyte distribution is declared ``normal``.

Log-normal (asymmetric), CVs as FRACTIONS (0.05, not 5):
    SDA^2 = ln(CVa^2 + 1)
    SDI^2 = ln(CVi^2 + 1)
    RCVpos = 100 * (exp(+z * sqrt(2) * sqrt(SDA^2 + SDI^2)) - 1)
    RCVneg = 100 * (exp(-z * sqrt(2) * sqrt(SDA^2 + SDI^2)) - 1)

Symmetric (normal): RCV = z * sqrt(2) * sqrt(CVa^2 + CVi^2)  (as a percent).

z = 1.96 (95%), 2.58 (99%), 1.65 (one-sided 95%).
Validation: HbA1c CVi ~1.5% CVa ~1% -> RCV ~ +/-5%.

Index of Individuality II = sqrt(CVi^2 + CVa^2) / CVg; II < 0.6 means population
reference ranges are misleading and personal-baseline RCV is required.

Pure python only -- no heavy imports at module top.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from garmindash.logging import get_logger

log = get_logger(__name__)

Z_95 = 1.96
Z_99 = 2.58
Z_95_ONE_SIDED = 1.65

DIST_LOGNORMAL = "lognormal"
DIST_NORMAL = "normal"

II_MISLEADING_THRESHOLD = 0.6

_SQRT2 = math.sqrt(2.0)


def _as_fraction(cv: float) -> float:
    """Validate a CV supplied as a fraction (e.g. 0.05 for 5%)."""
    if cv < 0:
        raise ValueError("CV must be non-negative")
    if cv > 1.0:
        # Guardrail: a CV > 100% almost certainly means a percent was passed.
        log.warning("rcv.cv_gt_1", cv=cv, hint="CVs must be fractions, not percents")
    return cv


@dataclass(frozen=True)
class RcvBands:
    """Asymmetric RCV thresholds as percent change (positive and negative)."""

    rcv_pos_pct: float
    rcv_neg_pct: float
    z: float
    distribution: str

    def is_significant(self, percent_change: float) -> bool:
        """True when a % change exceeds the positive or negative RCV band."""
        return percent_change > self.rcv_pos_pct or percent_change < self.rcv_neg_pct


def rcv_lognormal(cva: float, cvi: float, *, z: float = Z_95) -> RcvBands:
    """Asymmetric log-normal RCV. ``cva``/``cvi`` are fractions."""
    cva = _as_fraction(cva)
    cvi = _as_fraction(cvi)
    sda2 = math.log(cva**2 + 1.0)
    sdi2 = math.log(cvi**2 + 1.0)
    spread = z * _SQRT2 * math.sqrt(sda2 + sdi2)
    rcv_pos = 100.0 * (math.exp(spread) - 1.0)
    rcv_neg = 100.0 * (math.exp(-spread) - 1.0)
    return RcvBands(
        rcv_pos_pct=rcv_pos,
        rcv_neg_pct=rcv_neg,
        z=z,
        distribution=DIST_LOGNORMAL,
    )


def rcv_symmetric(cva: float, cvi: float, *, z: float = Z_95) -> RcvBands:
    """Symmetric Fraser-Harris RCV (normal distribution). CVs as fractions.

    Returns bands as percent change; ``rcv_neg_pct`` is the negation of the
    positive band.
    """
    cva = _as_fraction(cva)
    cvi = _as_fraction(cvi)
    rcv = z * _SQRT2 * math.sqrt(cva**2 + cvi**2) * 100.0
    return RcvBands(
        rcv_pos_pct=rcv,
        rcv_neg_pct=-rcv,
        z=z,
        distribution=DIST_NORMAL,
    )


def reference_change_value(
    cva: float,
    cvi: float,
    *,
    z: float = Z_95,
    distribution: str = DIST_LOGNORMAL,
) -> RcvBands:
    """Compute RCV bands, dispatching on ``distribution`` (default log-normal)."""
    if distribution == DIST_NORMAL:
        return rcv_symmetric(cva, cvi, z=z)
    if distribution == DIST_LOGNORMAL:
        return rcv_lognormal(cva, cvi, z=z)
    raise ValueError(f"unknown distribution {distribution!r}")


def percent_change(previous: float, current: float) -> float:
    """Percent change from a previous same-assay result to the current one."""
    if previous == 0:
        raise ValueError("previous value must be non-zero for percent change")
    return (current - previous) / abs(previous) * 100.0


@dataclass(frozen=True)
class RcvVerdict:
    """Outcome of a significant-change test between two serial results."""

    percent_change: float
    significant: bool
    direction: str  # 'increase' | 'decrease' | 'no_change'
    bands: RcvBands


def significant_change(
    previous: float,
    current: float,
    cva: float,
    cvi: float,
    *,
    z: float = Z_95,
    distribution: str = DIST_LOGNORMAL,
) -> RcvVerdict:
    """Test whether the change between two same-assay results is significant."""
    bands = reference_change_value(cva, cvi, z=z, distribution=distribution)
    pct = percent_change(previous, current)
    sig = bands.is_significant(pct)
    if not sig:
        direction = "no_change"
    elif current > previous:
        direction = "increase"
    else:
        direction = "decrease"
    return RcvVerdict(
        percent_change=pct,
        significant=sig,
        direction=direction,
        bands=bands,
    )


def index_of_individuality(cvi: float, cva: float, cvg: float) -> float:
    """II = sqrt(CVi^2 + CVa^2) / CVg. CVs as fractions. CVg must be > 0."""
    if cvg <= 0:
        raise ValueError("CVg must be positive")
    return math.sqrt(_as_fraction(cvi) ** 2 + _as_fraction(cva) ** 2) / cvg


def population_ranges_misleading(cvi: float, cva: float, cvg: float) -> bool:
    """True when II < 0.6 (personal-baseline RCV required over population ranges)."""
    return index_of_individuality(cvi, cva, cvg) < II_MISLEADING_THRESHOLD
