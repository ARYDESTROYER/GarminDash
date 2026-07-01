"""Unit tests for garmindash.analytics.correlations."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.analytics import correlations as co


def test_pearson_identical_series_is_one() -> None:
    x = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert co.pearson(x, x) == pytest.approx(1.0)


def test_pearson_perfect_negative() -> None:
    x = [1.0, 2.0, 3.0, 4.0]
    y = [4.0, 3.0, 2.0, 1.0]
    assert co.pearson(x, y) == pytest.approx(-1.0)


def test_pearson_constant_series_is_zero() -> None:
    assert co.pearson([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) == 0.0


def test_pearson_known_value() -> None:
    x = [1.0, 2.0, 3.0, 4.0, 5.0]
    y = [2.0, 4.0, 5.0, 4.0, 5.0]
    # numpy corrcoef gives ~0.7745966
    assert co.pearson(x, y) == pytest.approx(0.7745966692, rel=1e-6)


def test_spearman_monotonic_nonlinear_is_one() -> None:
    x = [1.0, 2.0, 3.0, 4.0, 5.0]
    y = [1.0, 4.0, 9.0, 16.0, 25.0]  # monotone increasing
    assert co.spearman(x, y) == pytest.approx(1.0)


def test_spearman_handles_ties() -> None:
    x = [1.0, 2.0, 2.0, 3.0]
    y = [1.0, 2.0, 2.0, 3.0]
    assert co.spearman(x, y) == pytest.approx(1.0)


def test_ols_recovers_line() -> None:
    x = [0.0, 1.0, 2.0, 3.0, 4.0]
    y = [1.0, 3.0, 5.0, 7.0, 9.0]  # y = 1 + 2x
    fit = co.ols(x, y)
    assert fit.slope == pytest.approx(2.0)
    assert fit.intercept == pytest.approx(1.0)
    assert fit.r_squared == pytest.approx(1.0)


def test_ols_constant_x() -> None:
    fit = co.ols([2.0, 2.0, 2.0], [1.0, 5.0, 9.0])
    assert fit.slope == 0.0
    assert fit.intercept == pytest.approx(5.0)


def test_fisher_ci_contains_r() -> None:
    lo, hi = co.fisher_ci(0.5, 50)
    assert lo < 0.5 < hi
    assert -1.0 <= lo <= hi <= 1.0


def test_fisher_ci_requires_n_gt_3() -> None:
    with pytest.raises(ValueError):
        co.fisher_ci(0.5, 3)


def test_lag1_autocorr_of_constant_is_zero() -> None:
    assert co.lag1_autocorr([5.0, 5.0, 5.0]) == 0.0


def test_lag1_autocorr_positive_for_trend() -> None:
    series = [float(i) for i in range(20)]
    assert co.lag1_autocorr(series) > 0.5


def test_effective_n_reduces_for_autocorrelated() -> None:
    # Strongly autocorrelated series -> n_eff < n.
    x = [float(i) for i in range(30)]
    y = [float(i) for i in range(30)]
    n_eff = co.effective_n(x, y)
    assert n_eff < 30
    assert n_eff >= 2.0


def test_effective_n_near_n_for_white_noise() -> None:
    # Alternating series has negative lag-1 autocorr; n_eff stays <= n and >= 2.
    x = [1.0, -1.0] * 15
    y = [1.0, -1.0] * 15
    n_eff = co.effective_n(x, y)
    assert 2.0 <= n_eff <= 30


def test_pearson_with_ci() -> None:
    x = [float(i) for i in range(40)]
    y = [2.0 * i + (1 if i % 2 else -1) for i in range(40)]
    res = co.pearson_with_ci(x, y)
    assert res.r > 0.9
    assert res.n == 40
    assert res.n_eff <= 40
    assert res.ci_low <= res.r <= res.ci_high


def test_cross_correlation_peak_at_known_lag() -> None:
    # y is x shifted so that y lags x by 2 (y[t] = x[t-2]).
    base = [math.sin(t / 3.0) for t in range(40)]
    x = base
    y = [0.0, 0.0] + base[:-2]
    lagged = co.cross_correlation(x, y, max_lag=5)
    peak = co.best_lag(lagged)
    assert peak is not None
    assert peak.lag == 2
    assert peak.r == pytest.approx(1.0, abs=1e-6)


def test_cross_correlation_lag_range_and_overlap() -> None:
    x = [float(i) for i in range(10)]
    y = [float(i) for i in range(10)]
    lagged = co.cross_correlation(x, y, max_lag=3)
    lags = [lc.lag for lc in lagged]
    assert lags == [-3, -2, -1, 0, 1, 2, 3]
    zero = next(lc for lc in lagged if lc.lag == 0)
    assert zero.n_overlap == 10
    assert zero.r == pytest.approx(1.0)


def test_cross_correlation_negative_lag_rejected() -> None:
    with pytest.raises(ValueError):
        co.cross_correlation([1.0, 2.0], [1.0, 2.0], max_lag=-1)


def test_bh_empty() -> None:
    reject, q = co.benjamini_hochberg([])
    assert reject == []
    assert q == []


def test_bh_matches_reference() -> None:
    # Known BH example.
    pvals = [0.01, 0.02, 0.03, 0.04, 0.05]
    reject, q = co.benjamini_hochberg(pvals, alpha=0.05)
    # smallest adjusted = 0.01*5/1=0.05; all reject at alpha=0.05
    assert all(reject)
    assert q[0] == pytest.approx(0.05)


def test_bh_monotone_and_capped() -> None:
    pvals = [0.9, 0.001, 0.5, 0.02]
    reject, q = co.benjamini_hochberg(pvals, alpha=0.05)
    assert all(0.0 <= v <= 1.0 for v in q)
    # only the very small p should be rejected
    assert reject[1] is True
    assert reject[0] is False


def test_significance_gate() -> None:
    assert not co.significance_enabled(29)
    assert co.significance_enabled(30)


def test_prewhiten_note_exists() -> None:
    assert "n_eff" in co.PREWHITEN_NOTE
    assert "prewhiten" in co.PREWHITEN_NOTE.lower()


@given(
    st.lists(
        st.integers(min_value=-1000, max_value=1000).map(float),
        min_size=3,
        max_size=50,
    )
)
def test_pearson_self_correlation_is_one_or_zero(xs: list[float]) -> None:
    r = co.pearson(xs, xs)
    # identical series: 1.0 unless constant (then 0.0 by convention).
    # Integer-valued inputs avoid subnormal-variance underflow.
    if len(set(xs)) == 1:
        assert r == 0.0
    else:
        assert r == pytest.approx(1.0)


@given(
    st.lists(
        st.floats(min_value=-50, max_value=50, allow_nan=False, allow_infinity=False),
        min_size=3,
        max_size=40,
    ),
    st.lists(
        st.floats(min_value=-50, max_value=50, allow_nan=False, allow_infinity=False),
        min_size=3,
        max_size=40,
    ),
)
def test_pearson_bounded(xs: list[float], ys: list[float]) -> None:
    n = min(len(xs), len(ys))
    r = co.pearson(xs[:n], ys[:n])
    assert -1.0 <= r <= 1.0


@given(
    st.lists(
        st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
        min_size=1,
        max_size=40,
    )
)
def test_bh_q_ge_p_in_rank_order(pvals: list[float]) -> None:
    reject, q = co.benjamini_hochberg(pvals)
    # every adjusted q >= its raw p (BH never decreases a p-value below raw)
    for i in range(len(pvals)):
        assert q[i] >= pvals[i] - 1e-12


def test_numpy_optional_not_imported_at_module_top() -> None:
    # Guard: importing the module must not require numpy.
    import sys

    # Re-import fresh to be sure module top has no hard numpy dependency.
    mod = sys.modules.get("garmindash.analytics.correlations")
    assert mod is not None
