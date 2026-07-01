"""Unit tests for garmindash.analytics.readiness."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.analytics import readiness as rd


def test_building_baseline_returns_no_score() -> None:
    res = rd.compute_readiness(
        ln_rmssd_today=4.0,
        ln_rmssd_baseline_mean=4.0,
        ln_rmssd_baseline_sd=0.2,
        rhr_today=55,
        rhr_baseline_mean=55,
        rhr_baseline_sd=3,
        n_baseline_days=10,
    )
    assert not res.ready
    assert res.score is None


def test_baseline_day_scores_fifty() -> None:
    # Today exactly at baseline -> z=0 for both -> score 50.
    res = rd.compute_readiness(
        ln_rmssd_today=4.0,
        ln_rmssd_baseline_mean=4.0,
        ln_rmssd_baseline_sd=0.2,
        rhr_today=55,
        rhr_baseline_mean=55,
        rhr_baseline_sd=3,
        n_baseline_days=20,
    )
    assert res.ready
    assert res.score == pytest.approx(50.0)
    assert res.composite_z == pytest.approx(0.0)


def test_higher_hrv_lower_rhr_increases_score() -> None:
    res = rd.compute_readiness(
        ln_rmssd_today=4.4,  # +2 sd
        ln_rmssd_baseline_mean=4.0,
        ln_rmssd_baseline_sd=0.2,
        rhr_today=49,  # 2 sd below baseline -> good
        rhr_baseline_mean=55,
        rhr_baseline_sd=3,
        n_baseline_days=20,
    )
    assert res.ready
    assert res.score > 50.0
    assert res.z_hrv == pytest.approx(2.0)
    assert res.z_rhr_inverted == pytest.approx(2.0)


def test_weights_default_65_35() -> None:
    # Only HRV moves (+3 sd, clamped), RHR at baseline. composite = 0.65*3.
    res = rd.compute_readiness(
        ln_rmssd_today=4.0 + 0.2 * 5,  # +5 sd -> clamps to +3
        ln_rmssd_baseline_mean=4.0,
        ln_rmssd_baseline_sd=0.2,
        rhr_today=55,
        rhr_baseline_mean=55,
        rhr_baseline_sd=3,
        n_baseline_days=20,
    )
    assert res.composite_z == pytest.approx(0.65 * 3.0)
    assert res.contributions["hrv"] == pytest.approx(0.65 * 3.0)
    assert res.contributions["rhr"] == pytest.approx(0.0)


def test_stress_included_when_weight_nonzero() -> None:
    w = rd.ReadinessWeights(w_hrv=0.5, w_rhr=0.3, w_stress=0.2)
    res = rd.compute_readiness(
        ln_rmssd_today=4.0,
        ln_rmssd_baseline_mean=4.0,
        ln_rmssd_baseline_sd=0.2,
        rhr_today=55,
        rhr_baseline_mean=55,
        rhr_baseline_sd=3,
        stress_today=30,
        stress_baseline_mean=40,
        stress_baseline_sd=10,  # 1 sd below -> good, inverted +1
        n_baseline_days=20,
        weights=w,
    )
    assert res.z_stress_inverted == pytest.approx(1.0)
    assert "stress" in res.contributions
    # composite = 0.2 * 1.0 (only stress deviates)
    assert res.composite_z == pytest.approx(0.2)


def test_zero_sd_skips_input_but_still_scores() -> None:
    # HRV SD is zero (skipped); only RHR contributes.
    res = rd.compute_readiness(
        ln_rmssd_today=4.0,
        ln_rmssd_baseline_mean=4.0,
        ln_rmssd_baseline_sd=0.0,
        rhr_today=49,
        rhr_baseline_mean=55,
        rhr_baseline_sd=3,
        n_baseline_days=20,
    )
    assert res.ready
    assert res.z_hrv is None
    # Only rhr term present -> effective weight 1.0 * clamp(2.0)
    assert res.composite_z == pytest.approx(2.0)


def test_weights_reject_nonpositive_sum() -> None:
    with pytest.raises(ValueError):
        rd.ReadinessWeights(w_hrv=0, w_rhr=0, w_stress=0).normalized()


def test_z_to_display_bounds() -> None:
    assert rd.z_to_display(-5) == 0.0
    assert rd.z_to_display(5) == 100.0
    assert rd.z_to_display(0) == 50.0


@given(
    st.floats(min_value=3.0, max_value=5.0, allow_nan=False),
    st.floats(min_value=40.0, max_value=70.0, allow_nan=False),
)
def test_score_always_in_0_100(hrv_today: float, rhr_today: float) -> None:
    res = rd.compute_readiness(
        ln_rmssd_today=hrv_today,
        ln_rmssd_baseline_mean=4.0,
        ln_rmssd_baseline_sd=0.2,
        rhr_today=rhr_today,
        rhr_baseline_mean=55,
        rhr_baseline_sd=3,
        n_baseline_days=20,
    )
    if res.ready and res.score is not None:
        assert 0.0 <= res.score <= 100.0
