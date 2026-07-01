"""Unit tests for garmindash.analytics.rcv."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.analytics import rcv


def test_hba1c_lognormal_rcv_about_5pct() -> None:
    # HbA1c CVi ~1.5%, CVa ~1% -> RCV ~ +/-5%.
    bands = rcv.rcv_lognormal(cva=0.01, cvi=0.015, z=rcv.Z_95)
    assert bands.rcv_pos_pct == pytest.approx(5.0, abs=0.6)
    assert bands.rcv_neg_pct == pytest.approx(-5.0, abs=0.6)
    # log-normal is asymmetric: |pos| slightly larger than |neg|
    assert abs(bands.rcv_pos_pct) > abs(bands.rcv_neg_pct)


def test_symmetric_rcv_is_symmetric() -> None:
    bands = rcv.rcv_symmetric(cva=0.02, cvi=0.05, z=rcv.Z_95)
    assert bands.rcv_pos_pct == pytest.approx(-bands.rcv_neg_pct)
    expected = rcv.Z_95 * math.sqrt(2) * math.sqrt(0.02**2 + 0.05**2) * 100
    assert bands.rcv_pos_pct == pytest.approx(expected)


def test_dispatch_default_is_lognormal() -> None:
    default = rcv.reference_change_value(0.01, 0.015)
    ln = rcv.rcv_lognormal(0.01, 0.015)
    assert default.rcv_pos_pct == pytest.approx(ln.rcv_pos_pct)
    assert default.distribution == rcv.DIST_LOGNORMAL


def test_dispatch_normal() -> None:
    bands = rcv.reference_change_value(0.02, 0.05, distribution=rcv.DIST_NORMAL)
    assert bands.distribution == rcv.DIST_NORMAL


def test_unknown_distribution_raises() -> None:
    with pytest.raises(ValueError):
        rcv.reference_change_value(0.01, 0.01, distribution="weird")


def test_percent_change() -> None:
    assert rcv.percent_change(100, 110) == pytest.approx(10.0)
    assert rcv.percent_change(100, 90) == pytest.approx(-10.0)
    with pytest.raises(ValueError):
        rcv.percent_change(0, 5)


def test_significant_change_increase() -> None:
    # Big change well beyond HbA1c ~5% RCV.
    v = rcv.significant_change(5.0, 6.0, cva=0.01, cvi=0.015)
    assert v.significant
    assert v.direction == "increase"
    assert v.percent_change == pytest.approx(20.0)


def test_significant_change_none() -> None:
    v = rcv.significant_change(5.0, 5.05, cva=0.01, cvi=0.015)  # +1%
    assert not v.significant
    assert v.direction == "no_change"


def test_significant_change_decrease() -> None:
    v = rcv.significant_change(6.0, 5.0, cva=0.01, cvi=0.015)
    assert v.significant
    assert v.direction == "decrease"


def test_index_of_individuality_and_flag() -> None:
    # TSH-like: high within-subject CV vs group -> II < 0.6.
    ii = rcv.index_of_individuality(cvi=0.19, cva=0.05, cvg=0.40)
    assert ii == pytest.approx(math.sqrt(0.19**2 + 0.05**2) / 0.40)
    assert rcv.population_ranges_misleading(cvi=0.19, cva=0.05, cvg=0.40)
    # High within-subject variation relative to a small between-subject CVg
    # -> II >= 0.6, so population reference ranges are usable.
    assert rcv.index_of_individuality(cvi=0.10, cva=0.02, cvg=0.05) >= 0.6
    assert not rcv.population_ranges_misleading(cvi=0.10, cva=0.02, cvg=0.05)


def test_index_of_individuality_rejects_zero_cvg() -> None:
    with pytest.raises(ValueError):
        rcv.index_of_individuality(0.1, 0.05, 0.0)


def test_z_levels() -> None:
    ln95 = rcv.rcv_lognormal(0.02, 0.05, z=rcv.Z_95)
    ln99 = rcv.rcv_lognormal(0.02, 0.05, z=rcv.Z_99)
    assert ln99.rcv_pos_pct > ln95.rcv_pos_pct  # wider band at 99%


@given(
    st.floats(min_value=0.001, max_value=0.5, allow_nan=False),
    st.floats(min_value=0.001, max_value=0.5, allow_nan=False),
)
def test_lognormal_pos_gt_neg_magnitude(cva: float, cvi: float) -> None:
    bands = rcv.rcv_lognormal(cva, cvi)
    # positive band always strictly larger in magnitude than negative (asymmetry)
    assert bands.rcv_pos_pct > 0
    assert bands.rcv_neg_pct < 0
    assert abs(bands.rcv_pos_pct) >= abs(bands.rcv_neg_pct)


@given(
    st.floats(min_value=0.001, max_value=0.3, allow_nan=False),
    st.floats(min_value=0.001, max_value=0.3, allow_nan=False),
    st.floats(min_value=1.0, max_value=3.0, allow_nan=False),
)
def test_larger_cv_widens_band(cva: float, cvi: float, z: float) -> None:
    small = rcv.rcv_lognormal(cva, cvi, z=z)
    big = rcv.rcv_lognormal(cva * 1.5, cvi * 1.5, z=z)
    assert big.rcv_pos_pct > small.rcv_pos_pct
