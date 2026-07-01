"""HRV baseline analytics.

All HRV math runs on ``ln(rMSSD)`` (natural log of the root-mean-square of
successive R-R differences, in ms) per design/analytics.md. We compute:

* a short 7-day rolling *trend* mean (the line the user sees), and
* a long 60-day rolling *baseline* mean + population-style SD (the reference for
  z-scores and the smallest-worthwhile-change band).

The smallest-worthwhile-change (SWC, Hopkins 2000) is ``0.5 * SD`` of the
individual's rolling baseline. A night is "meaningfully changed" when the 7-day
trend mean moves more than ``1 * SD`` from the baseline mean; within ``0.5 * SD``
is "normal".

Pure python only -- no heavy imports at module top.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from garmindash.logging import get_logger

log = get_logger(__name__)

# Minimum baseline history before any HRV z-score / SWC band is trustworthy.
MIN_BASELINE_DAYS = 14
TREND_WINDOW_DAYS = 7
BASELINE_WINDOW_DAYS = 60
SWC_FACTOR = 0.5
LN_DISPLAY_SCALE = 20.0  # rmssdx20 = ln(rMSSD) * 20 -> stable 0-100 display scale

# SWC band classifications.
BAND_NORMAL = "normal"
BAND_CHANGED = "meaningfully_changed"
BAND_BUILDING = "building_baseline"


def ln_rmssd(rmssd_ms: float) -> float:
    """Natural log of rMSSD (ms). rMSSD must be strictly positive."""
    if rmssd_ms <= 0:
        raise ValueError(f"rMSSD must be > 0, got {rmssd_ms!r}")
    return math.log(rmssd_ms)


def rmssdx20(rmssd_ms: float) -> float:
    """Stable 0-100-ish display scale: ``ln(rMSSD) * 20``."""
    return ln_rmssd(rmssd_ms) * LN_DISPLAY_SCALE


def mean(values: list[float]) -> float:
    """Arithmetic mean; raises on empty input."""
    if not values:
        raise ValueError("mean() of empty sequence")
    return math.fsum(values) / len(values)


def sample_sd(values: list[float]) -> float:
    """Sample (n-1) standard deviation. Returns 0.0 for a single point."""
    n = len(values)
    if n < 2:
        return 0.0
    mu = mean(values)
    var = math.fsum((x - mu) ** 2 for x in values) / (n - 1)
    return math.sqrt(var)


@dataclass(frozen=True)
class HrvBaseline:
    """Snapshot of a person's HRV baseline on a given night.

    All ``*_ln`` fields are in ln(rMSSD) units. ``ready`` is False while there is
    insufficient baseline history (< :data:`MIN_BASELINE_DAYS`).
    """

    n_baseline: int
    baseline_mean_ln: float
    baseline_sd_ln: float
    trend_mean_ln: float
    swc_ln: float
    z_score: float | None
    band: str
    ready: bool

    @property
    def swc_lower_ln(self) -> float:
        return self.baseline_mean_ln - self.swc_ln

    @property
    def swc_upper_ln(self) -> float:
        return self.baseline_mean_ln + self.swc_ln


def _tail(values: list[float], window: int) -> list[float]:
    """Trailing ``window`` values (or all of them if fewer exist)."""
    if window <= 0:
        raise ValueError("window must be positive")
    return values[-window:]


def classify_band(
    trend_mean_ln: float,
    baseline_mean_ln: float,
    baseline_sd_ln: float,
) -> str:
    """SWC band for a trend mean relative to the baseline.

    * within ``0.5 * SD`` -> ``normal``
    * beyond ``1 * SD``   -> ``meaningfully_changed``
    * in between          -> ``normal`` (soft zone; not yet flagged)
    """
    if baseline_sd_ln <= 0:
        return BAND_NORMAL
    delta = abs(trend_mean_ln - baseline_mean_ln)
    if delta > baseline_sd_ln:
        return BAND_CHANGED
    return BAND_NORMAL


def compute_baseline(
    ln_series: list[float],
    *,
    min_days: int = MIN_BASELINE_DAYS,
    trend_window: int = TREND_WINDOW_DAYS,
    baseline_window: int = BASELINE_WINDOW_DAYS,
) -> HrvBaseline:
    """Compute an :class:`HrvBaseline` from a chronological ln(rMSSD) series.

    ``ln_series`` is ordered oldest-first, one value per *nocturnal* night
    (confound days already excluded upstream). The last element is "today".

    Returns a ``ready=False`` baseline (band ``building_baseline``) until at least
    ``min_days`` nights are available.
    """
    if not ln_series:
        raise ValueError("ln_series must be non-empty")

    n = len(ln_series)
    baseline_vals = _tail(ln_series, baseline_window)
    trend_vals = _tail(ln_series, trend_window)

    baseline_mean = mean(baseline_vals)
    baseline_std = sample_sd(baseline_vals)
    trend_mean = mean(trend_vals)
    swc = SWC_FACTOR * baseline_std

    if n < min_days:
        log.debug("hrv.baseline_building", n=n, min_days=min_days)
        return HrvBaseline(
            n_baseline=n,
            baseline_mean_ln=baseline_mean,
            baseline_sd_ln=baseline_std,
            trend_mean_ln=trend_mean,
            swc_ln=swc,
            z_score=None,
            band=BAND_BUILDING,
            ready=False,
        )

    today = ln_series[-1]
    z = (today - baseline_mean) / baseline_std if baseline_std > 0 else None
    band = classify_band(trend_mean, baseline_mean, baseline_std)
    return HrvBaseline(
        n_baseline=len(baseline_vals),
        baseline_mean_ln=baseline_mean,
        baseline_sd_ln=baseline_std,
        trend_mean_ln=trend_mean,
        swc_ln=swc,
        z_score=z,
        band=band,
        ready=True,
    )


def z_score(value_ln: float, baseline_mean_ln: float, baseline_sd_ln: float) -> float | None:
    """z of a single ln(rMSSD) reading vs baseline. None if SD is zero."""
    if baseline_sd_ln <= 0:
        return None
    return (value_ln - baseline_mean_ln) / baseline_sd_ln
