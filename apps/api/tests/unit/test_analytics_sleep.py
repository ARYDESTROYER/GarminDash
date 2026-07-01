"""Unit tests for garmindash.analytics.sleep."""

from __future__ import annotations

import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.analytics import sleep as sl


def test_tst_excludes_awake_and_unmeasurable() -> None:
    stages = sl.SleepStages(
        deep_s=3600, light_s=7200, rem_s=5400, awake_s=1800, unmeasurable_s=600
    )
    assert stages.tst_s == 3600 + 7200 + 5400


def test_sleep_efficiency() -> None:
    # TST 16200s, TIB 18000s -> 90%
    assert sl.sleep_efficiency(16200, 18000) == pytest.approx(90.0)
    assert sl.sleep_efficiency(100, 0) is None


def test_stage_proportions_sum_to_100() -> None:
    stages = sl.SleepStages(deep_s=3600, light_s=7200, rem_s=5400)
    props = sl.stage_proportions(stages)
    assert sum(props.values()) == pytest.approx(100.0)


def test_summarize_night() -> None:
    stages = sl.SleepStages(deep_s=3600, light_s=7200, rem_s=5400, awake_s=1800)
    summ = sl.summarize_night(stages, tib_s=18000)
    assert summ.tst_s == 16200
    assert summ.efficiency_pct == pytest.approx(90.0)


def test_circular_mean_wraps_midnight() -> None:
    # 23:00 (82800s) and 01:00 (3600s) -> circular mean ~ midnight (0s).
    m = sl.circular_mean_seconds([82800, 3600])
    assert m is not None
    # near 0 or near 86400
    assert min(m, sl.SECONDS_PER_DAY - m) < 60


def test_circular_sd_small_for_tight_cluster() -> None:
    onsets = [82800, 82860, 82740, 82800]  # ~23:00 +/- 1 min
    sd = sl.circular_sd_seconds(onsets)
    assert sd is not None
    assert sd < 600  # under 10 minutes


def test_circular_sd_no_midnight_bug() -> None:
    # Onsets straddling midnight: 23:59 and 00:01. Arithmetic SD would be ~12h;
    # circular SD must be tiny (2 minutes apart).
    onsets = [86340, 60]  # 23:59:00 and 00:01:00
    sd = sl.circular_sd_seconds(onsets)
    assert sd is not None
    assert sd < 3600  # well under an hour (arithmetic would give ~half a day)


def test_circular_sd_needs_two_points() -> None:
    assert sl.circular_sd_seconds([100.0]) is None


def test_timing_consistency_shape() -> None:
    onsets = [82800, 82860, 82740, 82800, 82900, 82700, 82800]
    wakes = [25200, 25260, 25140, 25200, 25300, 25100, 25200]
    durs = [28800] * 7
    tc = sl.timing_consistency(onsets, wakes, durs)
    assert tc.n_nights == 7
    assert tc.onset_sd_s is not None and tc.onset_sd_s < 600
    assert tc.midpoint_sd_s is not None


def _perfect_day(n_epochs: int = sl.EPOCHS_PER_DAY) -> list[int | None]:
    # Sleep for the first third of the day, awake the rest -> identical each day.
    third = n_epochs // 3
    return [1] * third + [0] * (n_epochs - third)


def test_sri_identical_days_is_100() -> None:
    days = [_perfect_day() for _ in range(10)]
    res = sl.sleep_regularity_index(days)
    assert res.ready
    assert res.sri == pytest.approx(100.0)


def test_sri_random_opposite_days_is_minus_100() -> None:
    n = sl.EPOCHS_PER_DAY
    on = [1] * n
    off = [0] * n
    # Alternate fully-asleep / fully-awake days -> every consecutive pair differs.
    days: list[list[int | None]] = []
    for i in range(10):
        days.append(list(on) if i % 2 == 0 else list(off))
    res = sl.sleep_regularity_index(days)
    assert res.ready
    assert res.sri == pytest.approx(-100.0)


def test_sri_not_clamped_at_zero() -> None:
    # A regime that yields a negative SRI must stay negative, not clamp to 0.
    n = 100
    days: list[list[int | None]] = []
    for i in range(8):
        days.append([1] * n if i % 2 == 0 else [0] * n)
    res = sl.sleep_regularity_index(days, min_days=7)
    assert res.sri is not None
    assert res.sri < 0.0


def test_sri_requires_min_days() -> None:
    days = [_perfect_day() for _ in range(5)]
    res = sl.sleep_regularity_index(days, min_days=7)
    assert not res.ready
    assert res.sri is None


def test_sri_excludes_low_valid_fraction_pairs() -> None:
    n = 100
    good = _perfect_day(n)
    mostly_missing: list[int | None] = [None] * 90 + [1] * 10  # 10% valid < 0.66
    days: list[list[int | None]] = [list(good) for _ in range(8)]
    days.insert(3, list(mostly_missing))
    res = sl.sleep_regularity_index(days, min_days=7)
    # The invalid day drops its pairs; remaining identical days -> SRI 100.
    assert res.ready
    assert res.sri == pytest.approx(100.0)


def test_sri_mismatched_lengths_raise() -> None:
    with pytest.raises(ValueError):
        sl.sleep_regularity_index([[1, 0], [1, 0, 1]])


@given(
    st.lists(
        st.floats(min_value=0.0, max_value=float(sl.SECONDS_PER_DAY - 1), allow_nan=False),
        min_size=2,
        max_size=30,
    )
)
def test_circular_sd_nonnegative(times: list[float]) -> None:
    sd = sl.circular_sd_seconds(times)
    if sd is not None:
        assert sd >= 0.0
        assert not math.isnan(sd)


@given(st.integers(min_value=7, max_value=20))
def test_sri_in_range(n_days: int) -> None:
    n = 50
    days: list[list[int | None]] = []
    for i in range(n_days):
        # deterministic pseudo-pattern
        days.append([1 if (j + i) % 3 else 0 for j in range(n)])
    res = sl.sleep_regularity_index(days, min_days=7)
    if res.sri is not None:
        assert -100.0 <= res.sri <= 100.0
