"""Unit tests for garmindash.analytics.training_load."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.analytics import training_load as tl


def test_hrmax_from_age() -> None:
    assert tl.hrmax_from_age(30) == pytest.approx(211 - 0.64 * 30)
    with pytest.raises(ValueError):
        tl.hrmax_from_age(0)


def test_hrr_clamped() -> None:
    assert tl.heart_rate_reserve_fraction(200, 60, 190) == 1.0  # above max -> 1
    assert tl.heart_rate_reserve_fraction(50, 60, 190) == 0.0  # below rest -> 0
    assert tl.heart_rate_reserve_fraction(125, 60, 190) == pytest.approx(0.5)
    with pytest.raises(ValueError):
        tl.heart_rate_reserve_fraction(120, 190, 190)


def test_banister_trimp_formula() -> None:
    # 60 min, HRr=0.5, male k=1.92
    val = tl.banister_trimp(60, 125, 60, 190, sex="male")
    expected = 60 * 0.5 * 0.64 * math.exp(1.92 * 0.5)
    assert val == pytest.approx(expected)


def test_banister_trimp_sex_changes_k() -> None:
    male = tl.banister_trimp(60, 125, 60, 190, sex="male")
    female = tl.banister_trimp(60, 125, 60, 190, sex="female")
    assert female < male  # smaller k for female at same HRr


def test_rolling_mean_guards_short_series() -> None:
    assert tl.rolling_mean([1, 2, 3], 7) is None
    assert tl.rolling_mean([1.0] * 7, 7) == 1.0


def test_ewma_constant_series_is_constant() -> None:
    assert tl.ewma([5.0] * 40, tl.LAMBDA_ACUTE) == pytest.approx(5.0)


def test_acwr_guards_below_28_days() -> None:
    res = tl.compute_acwr([10.0] * 27)
    assert not res.ready
    assert res.ratio_ra is None
    assert res.ratio_ewma is None
    assert res.flag is None


def test_acwr_constant_load_ratio_is_one() -> None:
    res = tl.compute_acwr([10.0] * 60)
    assert res.ready
    assert res.ratio_ra == pytest.approx(1.0)
    assert res.ratio_ewma == pytest.approx(1.0, rel=1e-6)
    assert res.flag == tl.FLAG_SWEET_SPOT
    assert not res.is_spike


def test_acwr_spike_flag() -> None:
    # 28 days low chronic, then a big acute spike.
    loads = [5.0] * 40 + [40.0] * 7
    res = tl.compute_acwr(loads)
    assert res.ready
    assert res.ratio_ra is not None and res.ratio_ra > tl.SPIKE_THRESHOLD
    assert res.is_spike
    assert res.flag == tl.FLAG_SPIKE


def test_monotony_and_strain() -> None:
    assert tl.monotony([10.0] * 7) is None  # zero SD
    loads = [10, 8, 12, 9, 11, 7, 13]
    m = tl.monotony([float(x) for x in loads])
    assert m is not None and m > 0
    s = tl.strain([float(x) for x in loads])
    assert s == pytest.approx(sum(loads) * m)


def test_lambda_values() -> None:
    assert pytest.approx(0.25) == tl.LAMBDA_ACUTE
    assert pytest.approx(2 / 29, rel=1e-6) == tl.LAMBDA_CHRONIC


@given(
    st.lists(
        st.floats(min_value=0.0, max_value=200.0, allow_nan=False, allow_infinity=False),
        min_size=28,
        max_size=90,
    )
)
def test_acwr_ratio_nonnegative_and_bounded(loads: list[float]) -> None:
    res = tl.compute_acwr(loads)
    assert res.ready
    if res.ratio_ra is not None:
        assert res.ratio_ra >= 0.0
    if res.ratio_ewma is not None:
        assert res.ratio_ewma >= 0.0


@given(
    st.floats(min_value=1.0, max_value=100.0, allow_nan=False, allow_infinity=False),
    st.integers(min_value=28, max_value=80),
)
def test_acwr_constant_any_level_is_one(level: float, n: int) -> None:
    res = tl.compute_acwr([level] * n)
    assert res.ratio_ra == pytest.approx(1.0)
    assert res.ratio_ewma == pytest.approx(1.0, rel=1e-6)
