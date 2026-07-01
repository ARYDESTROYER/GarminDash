"""n-of-1 correlation helpers: Pearson, Spearman, OLS, CIs, lagged CCF, BH-FDR.

Pure-python implementations with an optional numpy fast path (import-guarded).
The tested paths never require numpy: it is only used opportunistically if
available. All statistics are for a single individual's aligned daily series.

Highlights (per design/analytics.md):

* Pearson + Spearman correlation of two aligned series (identical series -> 1.0).
* OLS slope / intercept / R^2 for a simple linear fit.
* 95% confidence interval on Pearson r via the Fisher z-transform.
* Lagged cross-correlation over +/- lag (positive lag: y lags x by k).
* Effective sample size ``n_eff = n * (1 - r1*s1)/(1 + r1*s1)`` (Chelton 1983)
  to correct CI/df for autocorrelation, plus a prewhitening note.
* Benjamini-Hochberg FDR helper over a vector of (pair, lag) p-values.

Whitening/ARIMA and statsmodels ccf are intentionally NOT imported here; this
module supplies the pure descriptive layer the nightly job composes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from garmindash.logging import get_logger

log = get_logger(__name__)

MIN_OBS_FOR_SIGNIFICANCE = 30
_Z_95 = 1.959963984540054  # two-sided 95%

PREWHITEN_NOTE = (
    "Raw daily health series are autocorrelated; the naive 1/sqrt(n) white-noise "
    "CI overstates significance. Prewhiten (ARIMA-filter the driver, apply the "
    "same filter to both series) before trusting a cross-correlation peak, and "
    "use n_eff (not n) for CIs and the correlation t-test df."
)


def _mean(xs: list[float]) -> float:
    if not xs:
        raise ValueError("mean of empty sequence")
    return math.fsum(xs) / len(xs)


def _check_pair(x: list[float], y: list[float]) -> int:
    n = len(x)
    if n != len(y):
        raise ValueError("series must be the same length")
    if n < 2:
        raise ValueError("need at least 2 aligned observations")
    return n


def pearson(x: list[float], y: list[float]) -> float:
    """Pearson product-moment correlation. Identical series -> 1.0.

    Returns 0.0 when either series is constant (undefined correlation).
    """
    n = _check_pair(x, y)
    mx, my = _mean(x), _mean(y)
    sxy = math.fsum((x[i] - mx) * (y[i] - my) for i in range(n))
    sxx = math.fsum((x[i] - mx) ** 2 for i in range(n))
    syy = math.fsum((y[i] - my) ** 2 for i in range(n))
    denom = math.sqrt(sxx * syy)
    if denom == 0:
        return 0.0
    r = sxy / denom
    return max(-1.0, min(1.0, r))


def _rank(values: list[float]) -> list[float]:
    """Fractional (average) ranks, handling ties."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg_rank = (i + j) / 2.0 + 1.0  # ranks are 1-based
        for k in range(i, j + 1):
            ranks[order[k]] = avg_rank
        i = j + 1
    return ranks


def spearman(x: list[float], y: list[float]) -> float:
    """Spearman rank correlation (Pearson on fractional ranks)."""
    _check_pair(x, y)
    return pearson(_rank(x), _rank(y))


@dataclass(frozen=True)
class OlsFit:
    """Simple OLS ``y = intercept + slope * x`` with goodness-of-fit."""

    slope: float
    intercept: float
    r_squared: float
    n: int


def ols(x: list[float], y: list[float]) -> OlsFit:
    """Ordinary least-squares slope/intercept and R^2. Slope 0 if x is constant."""
    n = _check_pair(x, y)
    mx, my = _mean(x), _mean(y)
    sxx = math.fsum((x[i] - mx) ** 2 for i in range(n))
    sxy = math.fsum((x[i] - mx) * (y[i] - my) for i in range(n))
    if sxx == 0:
        return OlsFit(slope=0.0, intercept=my, r_squared=0.0, n=n)
    slope = sxy / sxx
    intercept = my - slope * mx
    r = pearson(x, y)
    return OlsFit(slope=slope, intercept=intercept, r_squared=r * r, n=n)


@dataclass(frozen=True)
class CorrCI:
    """Pearson r with a Fisher-z 95% confidence interval."""

    r: float
    ci_low: float
    ci_high: float
    n: int
    n_eff: float


def fisher_ci(
    r: float,
    n: float,
    *,
    z_crit: float = _Z_95,
) -> tuple[float, float]:
    """Fisher z-transform 95% CI for a correlation ``r`` given sample size ``n``.

    ``n`` may be a fractional effective sample size (``n_eff``). Requires n > 3.
    Clamps ``r`` off +/-1 to keep atanh finite.
    """
    if n <= 3:
        raise ValueError("Fisher CI requires n > 3")
    r = max(-0.999999, min(0.999999, r))
    z = math.atanh(r)
    se = 1.0 / math.sqrt(n - 3.0)
    lo_z = z - z_crit * se
    hi_z = z + z_crit * se
    return math.tanh(lo_z), math.tanh(hi_z)


def lag1_autocorr(series: list[float]) -> float:
    """Lag-1 autocorrelation of a series. 0.0 if constant or < 2 points."""
    n = len(series)
    if n < 2:
        return 0.0
    m = _mean(series)
    num = math.fsum((series[i] - m) * (series[i - 1] - m) for i in range(1, n))
    den = math.fsum((series[i] - m) ** 2 for i in range(n))
    if den == 0:
        return 0.0
    return num / den


def effective_n(x: list[float], y: list[float]) -> float:
    """Effective sample size ``n * (1 - r1*s1)/(1 + r1*s1)`` (Chelton 1983).

    ``r1``/``s1`` are the lag-1 autocorrelations of the two series. Clamped to
    ``[2, n]`` so downstream CI/df math stays well-defined.
    """
    n = _check_pair(x, y)
    r1 = lag1_autocorr(x)
    s1 = lag1_autocorr(y)
    denom = 1.0 + r1 * s1
    if denom <= 0:
        return float(n)
    factor = (1.0 - r1 * s1) / denom
    n_eff = n * factor
    return max(2.0, min(float(n), n_eff))


def pearson_with_ci(x: list[float], y: list[float], *, use_n_eff: bool = True) -> CorrCI:
    """Pearson r plus a Fisher-z 95% CI, defaulting to the effective sample size."""
    n = _check_pair(x, y)
    r = pearson(x, y)
    n_eff = effective_n(x, y) if use_n_eff else float(n)
    ci_n = n_eff if use_n_eff else float(n)
    if ci_n > 3:
        lo, hi = fisher_ci(r, ci_n)
    else:
        lo, hi = float("nan"), float("nan")
    return CorrCI(r=r, ci_low=lo, ci_high=hi, n=n, n_eff=n_eff)


@dataclass(frozen=True)
class LaggedCorr:
    """One lag's cross-correlation. ``lag > 0`` means y lags x by ``lag`` days."""

    lag: int
    r: float
    n_overlap: int


def cross_correlation(
    x: list[float],
    y: list[float],
    max_lag: int,
) -> list[LaggedCorr]:
    """Lagged cross-correlation over ``-max_lag .. +max_lag``.

    For lag ``k > 0`` we correlate ``x[:-k]`` against ``y[k:]`` (y lags x by k).
    For ``k < 0`` the roles reverse. Each lag uses only its overlapping window;
    lags whose overlap is < 2 points are skipped.
    """
    _check_pair(x, y)
    if max_lag < 0:
        raise ValueError("max_lag must be non-negative")
    out: list[LaggedCorr] = []
    for lag in range(-max_lag, max_lag + 1):
        if lag == 0:
            xa, ya = x, y
        elif lag > 0:
            xa, ya = x[:-lag], y[lag:]
        else:
            k = -lag
            xa, ya = x[k:], y[:-k]
        if len(xa) < 2:
            continue
        out.append(LaggedCorr(lag=lag, r=pearson(xa, ya), n_overlap=len(xa)))
    return out


def best_lag(lagged: list[LaggedCorr]) -> LaggedCorr | None:
    """The lag with the largest absolute cross-correlation. None if empty."""
    if not lagged:
        return None
    return max(lagged, key=lambda lc: abs(lc.r))


def benjamini_hochberg(
    pvals: list[float],
    *,
    alpha: float = 0.05,
) -> tuple[list[bool], list[float]]:
    """Benjamini-Hochberg FDR over a p-value vector.

    Returns ``(reject, qvalues)`` aligned to the input order. ``qvalues`` are the
    BH-adjusted p-values (monotone, capped at 1.0); ``reject[i]`` is True when
    ``qvalues[i] <= alpha``. Matches statsmodels ``fdr_bh``.
    """
    m = len(pvals)
    if m == 0:
        return [], []
    if not 0 < alpha < 1:
        raise ValueError("alpha must be in (0, 1)")
    order = sorted(range(m), key=lambda i: pvals[i])
    q_sorted = [0.0] * m
    prev = 1.0
    # Walk largest -> smallest p to enforce monotonicity of adjusted values.
    for rank in range(m, 0, -1):
        idx = order[rank - 1]
        adj = pvals[idx] * m / rank
        prev = min(prev, adj)
        q_sorted[idx] = min(1.0, prev)
    reject = [q_sorted[i] <= alpha for i in range(m)]
    return reject, q_sorted


def significance_enabled(n_aligned: int) -> bool:
    """False (descriptive overlays only) when fewer than 30 aligned daily obs."""
    return n_aligned >= MIN_OBS_FOR_SIGNIFICANCE
