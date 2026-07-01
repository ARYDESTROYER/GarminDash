"""Training-load analytics: Banister TRIMP, EWMA load, and ACWR.

Default per-activity load is HR-based Banister TRIMPexp (Garmin consumer data
reliably has HR, rarely power). Acute:chronic workload ratio (ACWR) is computed
UNCOUPLED (acute excluded from chronic) in two flavours -- a 7:28 rolling average
and a 7:28 EWMA -- and is presented as an informational, explicitly
non-predictive trend with a soft 0.8-1.3 sweet-spot band and a >1.5 spike marker.

>=28 days of chronic history are required before an ACWR is reported; below that
the ratio is ``None`` and a guard flag is raised.

Pure python only -- no heavy imports at module top.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from garmindash.logging import get_logger

log = get_logger(__name__)

# Banister exponential-weighting constants.
TRIMP_K_MALE = 1.92
TRIMP_K_FEMALE = 1.67
_TRIMP_C = 0.64

# ACWR windows and EWMA time constants (lambda = 2/(N+1)).
ACUTE_DAYS = 7
CHRONIC_DAYS = 28
LAMBDA_ACUTE = 2.0 / (ACUTE_DAYS + 1)  # 0.25
LAMBDA_CHRONIC = 2.0 / (CHRONIC_DAYS + 1)  # ~0.0690

# Sweet-spot band + spike marker (informational only, NEVER gating).
SWEET_SPOT_LOW = 0.8
SWEET_SPOT_HIGH = 1.3
SPIKE_THRESHOLD = 1.5

FLAG_UNDERLOAD = "underload"
FLAG_SWEET_SPOT = "sweet_spot"
FLAG_HIGH = "high"
FLAG_SPIKE = "spike"


def hrmax_from_age(age_years: float) -> float:
    """Fallback HRmax = ``211 - 0.64 * age`` (Nes 2013). Mark low-confidence."""
    if age_years <= 0:
        raise ValueError("age must be positive")
    return 211.0 - 0.64 * age_years


def heart_rate_reserve_fraction(hr_avg: float, hr_rest: float, hr_max: float) -> float:
    """HRr = (HRavg - HRrest) / (HRmax - HRrest), clamped to [0, 1]."""
    denom = hr_max - hr_rest
    if denom <= 0:
        raise ValueError(f"HRmax ({hr_max}) must exceed HRrest ({hr_rest})")
    hrr = (hr_avg - hr_rest) / denom
    return min(1.0, max(0.0, hrr))


def banister_trimp(
    duration_min: float,
    hr_avg: float,
    hr_rest: float,
    hr_max: float,
    *,
    sex: str = "male",
) -> float:
    """Banister TRIMPexp for one activity.

    ``TRIMP = D * HRr * 0.64 * e^(k * HRr)``, D in minutes, ``k`` = 1.92 (male)
    or 1.67 (female). Requires both HRrest and HRmax.
    """
    if duration_min < 0:
        raise ValueError("duration must be non-negative")
    k = TRIMP_K_FEMALE if sex.lower().startswith("f") else TRIMP_K_MALE
    hrr = heart_rate_reserve_fraction(hr_avg, hr_rest, hr_max)
    return duration_min * hrr * _TRIMP_C * math.exp(k * hrr)


def rolling_mean(series: list[float], window: int) -> float | None:
    """Mean of the trailing ``window`` values; None if fewer are available."""
    if window <= 0:
        raise ValueError("window must be positive")
    if len(series) < window:
        return None
    tail = series[-window:]
    return math.fsum(tail) / window


def ewma(series: list[float], lam: float, *, seed: float | None = None) -> float | None:
    """Exponentially-weighted moving average of a chronological series.

    ``s_t = lam * x_t + (1 - lam) * s_{t-1}``, seeded with the first observation
    (or ``seed`` if given). Returns None for an empty series.
    """
    if not 0 < lam <= 1:
        raise ValueError("lambda must be in (0, 1]")
    if not series:
        return None
    s = series[0] if seed is None else seed
    for x in series:
        s = lam * x + (1.0 - lam) * s
    return s


def _flag(ratio: float) -> str:
    if ratio >= SPIKE_THRESHOLD:
        return FLAG_SPIKE
    if ratio > SWEET_SPOT_HIGH:
        return FLAG_HIGH
    if ratio < SWEET_SPOT_LOW:
        return FLAG_UNDERLOAD
    return FLAG_SWEET_SPOT


@dataclass(frozen=True)
class AcwrResult:
    """Both ACWR variants for one day plus display flags.

    ``ratio_ra`` / ``ratio_ewma`` are ``None`` when fewer than
    :data:`CHRONIC_DAYS` daily loads are available (``ready=False``). ACWR is a
    non-predictive informational trend; ``flag`` never gates alerts.
    """

    n_days: int
    acute_ra: float | None
    chronic_ra: float | None
    ratio_ra: float | None
    acute_ewma: float | None
    chronic_ewma: float | None
    ratio_ewma: float | None
    flag: str | None
    is_spike: bool
    ready: bool


def compute_acwr(
    daily_loads: list[float],
    *,
    acute_days: int = ACUTE_DAYS,
    chronic_days: int = CHRONIC_DAYS,
) -> AcwrResult:
    """Compute uncoupled 7:28 ACWR (rolling-average and EWMA) for the last day.

    ``daily_loads`` is a chronological per-day load series (missing days should be
    filled with 0.0 upstream). Chronic is UNCOUPLED: the acute window is excluded
    from the chronic average. Requires ``chronic_days`` history; otherwise returns
    an unready result with ``None`` ratios.
    """
    if acute_days <= 0 or chronic_days <= acute_days:
        raise ValueError("require 0 < acute_days < chronic_days")

    n = len(daily_loads)
    if n < chronic_days:
        log.debug("acwr.insufficient_chronic", n=n, need=chronic_days)
        return AcwrResult(
            n_days=n,
            acute_ra=None,
            chronic_ra=None,
            ratio_ra=None,
            acute_ewma=None,
            chronic_ewma=None,
            ratio_ewma=None,
            flag=None,
            is_spike=False,
            ready=False,
        )

    # Rolling-average variant, uncoupled chronic (exclude the acute window).
    acute_ra = rolling_mean(daily_loads, acute_days)
    chronic_window = daily_loads[-chronic_days:-acute_days]
    chronic_ra = math.fsum(chronic_window) / len(chronic_window)
    ratio_ra = acute_ra / chronic_ra if acute_ra is not None and chronic_ra > 0 else None

    # EWMA variant, uncoupled chronic (chronic EWMA over pre-acute history).
    acute_ewma = ewma(daily_loads, LAMBDA_ACUTE)
    chronic_ewma = ewma(daily_loads[:-acute_days], LAMBDA_CHRONIC)
    ratio_ewma = (
        acute_ewma / chronic_ewma
        if acute_ewma is not None and chronic_ewma not in (None, 0.0)
        else None
    )

    flag_ratio = ratio_ewma if ratio_ewma is not None else ratio_ra
    flag = _flag(flag_ratio) if flag_ratio is not None else None
    is_spike = flag == FLAG_SPIKE
    return AcwrResult(
        n_days=n,
        acute_ra=acute_ra,
        chronic_ra=chronic_ra,
        ratio_ra=ratio_ra,
        acute_ewma=acute_ewma,
        chronic_ewma=chronic_ewma,
        ratio_ewma=ratio_ewma,
        flag=flag,
        is_spike=is_spike,
        ready=True,
    )


def monotony(daily_loads: list[float]) -> float | None:
    """Foster training monotony = mean daily load / SD of daily load.

    None when SD is zero (perfectly uniform) or fewer than 2 days.
    """
    if len(daily_loads) < 2:
        return None
    mu = math.fsum(daily_loads) / len(daily_loads)
    var = math.fsum((x - mu) ** 2 for x in daily_loads) / (len(daily_loads) - 1)
    sd = math.sqrt(var)
    if sd <= 0:
        return None
    return mu / sd


def strain(daily_loads: list[float]) -> float | None:
    """Foster strain = weekly load total * monotony. None if monotony is None."""
    m = monotony(daily_loads)
    if m is None:
        return None
    return math.fsum(daily_loads) * m
