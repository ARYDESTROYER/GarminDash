"""Unit tests for garmindash.analytics.hrv."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.analytics import hrv


def test_ln_rmssd_and_display_scale() -> None:
    assert hrv.ln_rmssd(math.e) == pytest.approx(1.0)
    assert hrv.rmssdx20(math.e) == pytest.approx(20.0)


def test_ln_rmssd_rejects_nonpositive() -> None:
    with pytest.raises(ValueError):
        hrv.ln_rmssd(0.0)
    with pytest.raises(ValueError):
        hrv.ln_rmssd(-3.0)


def test_sample_sd_single_point_is_zero() -> None:
    assert hrv.sample_sd([4.2]) == 0.0
    assert hrv.sample_sd([]) == 0.0


def test_sample_sd_known_value() -> None:
    # values 2,4,4,4,5,5,7,9 -> sample sd = 2.13809...
    vals = [2, 4, 4, 4, 5, 5, 7, 9]
    assert hrv.sample_sd([float(v) for v in vals]) == pytest.approx(2.138089935, rel=1e-6)


def test_building_baseline_below_min_days() -> None:
    series = [3.9] * 10
    b = hrv.compute_baseline(series)
    assert not b.ready
    assert b.band == hrv.BAND_BUILDING
    assert b.z_score is None


def test_ready_baseline_zero_variance_gives_none_z() -> None:
    series = [3.9] * 20
    b = hrv.compute_baseline(series)
    assert b.ready
    assert b.baseline_sd_ln == 0.0
    assert b.z_score is None
    assert b.band == hrv.BAND_NORMAL
    assert b.swc_ln == 0.0


def test_meaningfully_changed_when_trend_exceeds_sd() -> None:
    # 60 baseline days around 3.9 with spread, then a run of high values so the
    # 7d trend mean sits well beyond 1 SD from the baseline mean.
    base = [3.9, 4.1] * 30  # 60 days, mean 4.0, nonzero SD
    high = [6.0] * 7
    series = base + high
    b = hrv.compute_baseline(series)
    assert b.ready
    assert b.band == hrv.BAND_CHANGED


def test_z_score_helper() -> None:
    assert hrv.z_score(4.0, 3.0, 0.5) == pytest.approx(2.0)
    assert hrv.z_score(4.0, 3.0, 0.0) is None


def test_swc_band_bounds_property() -> None:
    b = hrv.compute_baseline([3.8, 4.0, 3.9, 4.1] * 5)
    assert b.swc_lower_ln == pytest.approx(b.baseline_mean_ln - b.swc_ln)
    assert b.swc_upper_ln == pytest.approx(b.baseline_mean_ln + b.swc_ln)


@given(
    st.lists(
        st.floats(min_value=1.0, max_value=8.0, allow_nan=False, allow_infinity=False),
        min_size=14,
        max_size=120,
    )
)
def test_baseline_z_matches_manual(series: list[float]) -> None:
    b = hrv.compute_baseline(series)
    if b.baseline_sd_ln > 0:
        expected = (series[-1] - b.baseline_mean_ln) / b.baseline_sd_ln
        assert b.z_score == pytest.approx(expected, rel=1e-9, abs=1e-9)
    else:
        assert b.z_score is None


@given(
    st.floats(min_value=0.5, max_value=10.0, allow_nan=False, allow_infinity=False),
)
def test_swc_is_half_sd(sd_scale: float) -> None:
    # Build a series whose baseline SD is controlled, check SWC == 0.5*SD.
    series = [4.0 - sd_scale, 4.0 + sd_scale] * 10
    b = hrv.compute_baseline(series)
    assert b.swc_ln == pytest.approx(hrv.SWC_FACTOR * b.baseline_sd_ln)
