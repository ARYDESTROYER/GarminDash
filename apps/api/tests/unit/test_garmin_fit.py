"""Unit tests for the pure FIT numeric helpers (no garmin-fit-sdk import)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.ingest.garmin import fit_parser as fp


# --------------------------------------------------------------------------- epoch
def test_fit_epoch_offset_constant() -> None:
    assert fp.FIT_EPOCH_OFFSET_S == 631065600


def test_fit_epoch_known_value() -> None:
    # FIT ts 0 == 1989-12-31T00:00:00Z
    assert fp.fit_epoch_to_unix(0) == 631065600
    dt = fp.fit_epoch_to_datetime(0)
    assert dt == datetime(1989, 12, 31, tzinfo=UTC)


@given(st.integers(min_value=0, max_value=2**32 - 1))
def test_fit_epoch_roundtrip(fit_ts: int) -> None:
    assert fp.unix_to_fit_epoch(fp.fit_epoch_to_unix(fit_ts)) == fit_ts


# --------------------------------------------------------------------------- semicircles
def test_semicircle_known_values() -> None:
    assert fp.semicircles_to_deg(0) == 0.0
    # 2^31 semicircles == 180 degrees
    assert fp.semicircles_to_deg(2147483648) == pytest.approx(180.0)
    assert fp.semicircles_to_deg(-2147483648) == pytest.approx(-180.0)


@given(st.floats(min_value=-180.0, max_value=180.0, allow_nan=False, allow_infinity=False))
def test_semicircle_roundtrip_degrees(deg: float) -> None:
    sc = fp.deg_to_semicircles(deg)
    back = fp.semicircles_to_deg(sc)
    # semicircle resolution is ~8.4e-8 deg; allow one LSB of error.
    assert back == pytest.approx(deg, abs=1e-6)


@given(st.integers(min_value=-(2**31), max_value=2**31 - 1))
def test_semicircle_in_degree_range(sc: int) -> None:
    deg = fp.semicircles_to_deg(sc)
    assert -180.0 <= deg <= 180.0


# --------------------------------------------------------------------------- timestamp_16
def test_reconstruct_timestamp_16_no_rollover() -> None:
    # prev at a round base; sub advances by 100 within the same 2^16 window.
    prev = 1000000
    ts16 = (prev + 100) & 0xFFFF
    assert fp.reconstruct_timestamp_16(prev, ts16) == prev + 100


def test_reconstruct_timestamp_16_rollover() -> None:
    # prev just below a 2^16 boundary; ts16 wraps past it.
    prev = 0x1FFF0
    ts16 = 0x0005  # wrapped
    out = fp.reconstruct_timestamp_16(prev, ts16)
    assert out > prev
    assert (out & 0xFFFF) == ts16
    assert out - prev < 0x10000


@given(
    prev=st.integers(min_value=0, max_value=2**31),
    delta=st.integers(min_value=0, max_value=0xFFFF),
)
def test_reconstruct_timestamp_16_recovers_small_delta(prev: int, delta: int) -> None:
    ts16 = (prev + delta) & 0xFFFF
    out = fp.reconstruct_timestamp_16(prev, ts16)
    assert out == prev + delta
    assert 0 <= out - prev < 0x10000
