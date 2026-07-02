"""Unit tests for pure sync-decision helpers + GDPR suffix dispatch.

No garminconnect import at collection: sync.py's heavy orchestration is lazy, and
gdpr_import.py uses only stdlib zipfile/json plus the pure mappers.
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import UTC, date, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.ingest.garmin import gdpr_import
from garmindash.ingest.garmin.sync import (
    BACKOFF_CAP,
    BACKOFF_START,
    TRAILING_WINDOW_DAYS,
    SyncOutcome,
    SyncWindow,
    backoff_next,
    backoff_until,
    circuit_should_open,
    compute_sync_window,
    next_watermark,
    should_advance_watermark,
)


# --------------------------------------------------------------------------- window
def test_window_never_includes_today() -> None:
    today = date(2026, 7, 2)
    win = compute_sync_window(watermark=date(2026, 7, 1), today=today)
    assert win.end == date(2026, 7, 1)  # yesterday, never today
    assert today not in win.dates()


def test_window_first_run_uses_trailing_window() -> None:
    today = date(2026, 7, 8)
    win = compute_sync_window(watermark=None, today=today)
    assert win.end == date(2026, 7, 7)
    assert win.start == date(2026, 7, 7) - timedelta(days=TRAILING_WINDOW_DAYS - 1)
    assert len(win.dates()) == TRAILING_WINDOW_DAYS


def test_window_always_covers_trailing_seven_days() -> None:
    today = date(2026, 7, 20)
    # fresh watermark (yesterday) still re-fetches the trailing 7 days.
    win = compute_sync_window(watermark=date(2026, 7, 19), today=today)
    assert win.start <= date(2026, 7, 19) - timedelta(days=6)
    assert win.end == date(2026, 7, 19)


def test_window_stale_watermark_extends_start_back() -> None:
    today = date(2026, 7, 20)
    win = compute_sync_window(watermark=date(2026, 6, 1), today=today)
    assert win.start == date(2026, 6, 1)  # backfill from stale watermark
    assert win.end == date(2026, 7, 19)


def test_window_chunks_respect_cap() -> None:
    win = SyncWindow(start=date(2026, 1, 1), end=date(2026, 3, 1))
    chunks = win.chunks(max_days=27)
    for lo, hi in chunks:
        assert (hi - lo).days < 27
    # chunks are contiguous and cover the whole range
    assert chunks[0][0] == date(2026, 1, 1)
    assert chunks[-1][1] == date(2026, 3, 1)
    for (_, prev_hi), (next_lo, _) in zip(chunks, chunks[1:], strict=False):
        assert next_lo == prev_hi + timedelta(days=1)


def test_window_empty_when_start_after_end() -> None:
    win = SyncWindow(start=date(2026, 7, 5), end=date(2026, 7, 1))
    assert win.dates() == []
    assert win.chunks() == []


@given(
    wm_offset=st.integers(min_value=0, max_value=400),
    today=st.dates(min_value=date(2020, 1, 1), max_value=date(2030, 1, 1)),
)
def test_window_end_is_always_yesterday(wm_offset: int, today: date) -> None:
    watermark = today - timedelta(days=wm_offset)
    win = compute_sync_window(watermark=watermark, today=today)
    assert win.end == today - timedelta(days=1)
    assert win.start <= win.end or win.start > win.end  # total order holds


# --------------------------------------------------------------------------- watermark
def test_should_advance_on_data_and_empty_only() -> None:
    assert should_advance_watermark(SyncOutcome.DATA) is True
    assert should_advance_watermark(SyncOutcome.EMPTY) is True
    assert should_advance_watermark(SyncOutcome.ERROR) is False
    assert should_advance_watermark(SyncOutcome.RATE_LIMITED) is False


def test_next_watermark_advances_on_success() -> None:
    win = SyncWindow(start=date(2026, 7, 1), end=date(2026, 7, 8))
    assert next_watermark(date(2026, 7, 1), win, SyncOutcome.DATA) == date(2026, 7, 8)
    assert next_watermark(date(2026, 7, 1), win, SyncOutcome.EMPTY) == date(2026, 7, 8)


def test_next_watermark_blocked_on_error() -> None:
    win = SyncWindow(start=date(2026, 7, 1), end=date(2026, 7, 8))
    assert next_watermark(date(2026, 7, 1), win, SyncOutcome.ERROR) == date(2026, 7, 1)
    assert next_watermark(date(2026, 7, 1), win, SyncOutcome.RATE_LIMITED) == date(2026, 7, 1)


def test_next_watermark_never_moves_backward() -> None:
    win = SyncWindow(start=date(2026, 7, 1), end=date(2026, 7, 3))
    # existing watermark ahead of window end stays put
    assert next_watermark(date(2026, 7, 10), win, SyncOutcome.DATA) == date(2026, 7, 10)


def test_next_watermark_none_becomes_end() -> None:
    win = SyncWindow(start=date(2026, 7, 1), end=date(2026, 7, 3))
    assert next_watermark(None, win, SyncOutcome.DATA) == date(2026, 7, 3)
    assert next_watermark(None, win, SyncOutcome.ERROR) is None


# --------------------------------------------------------------------------- backoff
def test_backoff_schedule_24_then_48() -> None:
    assert backoff_next(1) == BACKOFF_START
    assert backoff_next(1) == timedelta(hours=24)
    assert backoff_next(2) == timedelta(hours=48)
    assert backoff_next(3) == BACKOFF_CAP  # capped at 48h
    assert backoff_next(10) == BACKOFF_CAP


def test_backoff_floor_and_cap() -> None:
    assert backoff_next(0) == BACKOFF_START  # <1 treated as first hit
    assert backoff_next(-5) == BACKOFF_START


@given(n=st.integers(min_value=-5, max_value=50))
def test_backoff_within_bounds(n: int) -> None:
    d = backoff_next(n)
    assert BACKOFF_START <= d <= BACKOFF_CAP


def test_backoff_until_is_future_utc() -> None:
    now = datetime(2026, 7, 2, 4, 0, tzinfo=UTC)
    until = backoff_until(now, 1)
    assert until == now + timedelta(hours=24)
    assert until.tzinfo is UTC


# --------------------------------------------------------------------------- circuit breaker
def test_circuit_opens_after_two_failures() -> None:
    assert circuit_should_open(0) is False
    assert circuit_should_open(1) is False
    assert circuit_should_open(2) is True
    assert circuit_should_open(5) is True


# --------------------------------------------------------------------------- GDPR dispatch
def test_dispatch_for_known_suffixes() -> None:
    assert (
        gdpr_import.dispatch_for("DI_CONNECT/DI-Connect-Wellness/2026_2026_123_sleepData.json")
        is gdpr_import.parse_sleep_data
    )
    assert (
        gdpr_import.dispatch_for("DI-Connect-Aggregator/UDSFile_20260701.json")
        is gdpr_import.parse_uds_aggregator
    )
    assert (
        gdpr_import.dispatch_for("DI-Connect-Metrics/MetricsMaxMetData_20260701.json")
        is gdpr_import.parse_max_met
    )
    assert (
        gdpr_import.dispatch_for("DI-Connect-Wellness/x_userBioMetrics.json")
        is gdpr_import.parse_biometrics
    )


def test_dispatch_for_hydration_suffixes() -> None:
    assert (
        gdpr_import.dispatch_for("DI-Connect-Wellness/2026_2026_123_hydration.json")
        is gdpr_import.parse_hydration
    )
    assert (
        gdpr_import.dispatch_for("DI-Connect-Wellness/2026_hydrationLogFile.json")
        is gdpr_import.parse_hydration
    )


def test_parse_hydration_records() -> None:
    body = json.dumps([{"calendarDate": "2026-07-01", "valueInML": 1200.0}]).encode()
    points = gdpr_import.parse_json_file("x_hydration.json", body)
    assert [p.metric_key for p in points] == ["garmin.hydration_intake"]
    assert points[0].value_num == 1200.0
    assert points[0].source == "gdpr_export"


def test_dispatch_for_unknown_returns_none() -> None:
    assert gdpr_import.dispatch_for("DI-Connect-User/user_profile.json") is None
    assert gdpr_import.dispatch_for("random.json") is None


def test_dispatch_case_insensitive() -> None:
    assert gdpr_import.dispatch_for("FOO_SLEEPDATA.JSON") is gdpr_import.parse_sleep_data


def test_parse_json_file_uses_calendar_date_bucket() -> None:
    body = json.dumps(
        [
            {
                "calendarDate": "2026-07-01",
                "sleepTimeSeconds": 27000,
                "deepSleepSeconds": 5400,
            }
        ]
    ).encode()
    points = gdpr_import.parse_json_file("x_sleepData.json", body)
    assert points
    assert all(p.effective_date == date(2026, 7, 1) for p in points)
    assert all(p.source == "gdpr_export" for p in points)


def test_parse_json_file_unknown_suffix_empty() -> None:
    assert gdpr_import.parse_json_file("mystery.json", b"[]") == []


def test_parse_json_file_bad_json_empty() -> None:
    assert gdpr_import.parse_json_file("x_sleepData.json", b"{not json") == []


def test_coerce_record_list_unwraps_single_list_key() -> None:
    wrapped = {"userMetricsWellness": [{"calendarDate": "2026-07-01", "totalSteps": 5}]}
    body = json.dumps(wrapped).encode()
    points = gdpr_import.parse_json_file("UDSFile_1.json", body)
    assert any(p.metric_key == "garmin.steps" and p.value_num == 5.0 for p in points)


# --------------------------------------------------------------------------- ZIP import
def _make_zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_import_zip_iterates_all_di_connect_dirs() -> None:
    sleep = json.dumps([{"calendarDate": "2026-07-01", "sleepTimeSeconds": 27000}]).encode()
    uds = json.dumps([{"calendarDate": "2026-07-01", "totalSteps": 12045}]).encode()
    unknown = json.dumps([{"calendarDate": "2026-07-01"}]).encode()
    data = _make_zip(
        {
            "DI_CONNECT/DI-Connect-Wellness/2026_123_sleepData.json": sleep,
            "DI_CONNECT/DI-Connect-Aggregator/UDSFile_1.json": uds,
            "DI_CONNECT/DI-Connect-User/user_profile.json": unknown,  # unknown suffix
        }
    )
    points = gdpr_import.import_zip(data)
    keys = {p.metric_key for p in points}
    assert "garmin.sleep_total" in keys
    assert "garmin.steps" in keys


def test_import_zip_recurses_nested_zip() -> None:
    sleep = json.dumps([{"calendarDate": "2026-07-01", "sleepTimeSeconds": 3600}]).encode()
    inner = _make_zip({"DI_CONNECT/DI-Connect-Wellness/a_sleepData.json": sleep})
    outer = _make_zip({"DI_CONNECT.zip": inner})
    points = gdpr_import.import_zip(outer)
    assert any(p.metric_key == "garmin.sleep_total" for p in points)


def test_import_zip_ignores_non_di_connect_files() -> None:
    junk = json.dumps([{"calendarDate": "2026-07-01", "sleepTimeSeconds": 3600}]).encode()
    data = _make_zip({"README/notes_sleepData.json": junk})  # not under DI-Connect-
    assert gdpr_import.import_zip(data) == []


# --------------------------------------------------------------- endpoints method map
def test_endpoints_method_map_is_pure_and_complete() -> None:
    from garmindash.ingest.garmin.endpoints import METHOD_MAP

    for logical in (
        "sleep",
        "hrv",
        "stress",
        "spo2",
        "heart_rates",
        "respiration",
        "hydration",
        "menstrual",
        "training_readiness",
        "training_status",
        "max_metrics",
        "user_summary",
        "body_battery",
        "body_composition",
        "daily_steps",
        "endurance_score",
        "hill_score",
        "activities_by_date",
        "download_activity",
    ):
        assert logical in METHOD_MAP
    assert METHOD_MAP["sleep"] == "get_sleep_data"
    assert METHOD_MAP["body_composition"] == "get_body_composition"
    assert METHOD_MAP["download_activity"] == "download_activity"
    # rhr (get_rhr_day) was removed deliberately: resting HR is already produced
    # by user_summary + heart_rates, and every extra call/day raises 429 risk.
    assert "rhr" not in METHOD_MAP


def test_method_map_and_mappers_are_a_bijection() -> None:
    """Every metric endpoint has a mapper under the same logical name and vice versa.

    ``download_activity`` is the ONLY exempt endpoint (declared in
    NON_METRIC_ENDPOINTS): it returns a FIT ZIP consumed by fit_parser, not JSON
    metrics. Any other drift between METHOD_MAP and mappers.MATRIX fails here.
    """
    from garmindash.ingest.garmin import mappers
    from garmindash.ingest.garmin.endpoints import (
        METHOD_MAP,
        NON_METRIC_ENDPOINTS,
        RANGE_ENDPOINTS,
    )

    metric_endpoints = set(METHOD_MAP) - NON_METRIC_ENDPOINTS
    mapper_keys = set(mappers.MATRIX)
    missing_mappers = metric_endpoints - mapper_keys
    orphan_mappers = mapper_keys - metric_endpoints
    assert not missing_mappers, f"METHOD_MAP endpoints without a mapper: {sorted(missing_mappers)}"
    assert not orphan_mappers, f"mappers with no METHOD_MAP endpoint: {sorted(orphan_mappers)}"
    assert {"download_activity"} == NON_METRIC_ENDPOINTS
    assert metric_endpoints >= RANGE_ENDPOINTS
    for logical in metric_endpoints:
        assert callable(mappers.MATRIX[logical])


def test_endpoints_module_imports_without_garminconnect() -> None:
    # Importing the wrapper must not require garminconnect (guarded in connect()).
    import garmindash.ingest.garmin.endpoints as ep

    client = ep.GarminClient(tokenstore="/tmp/does-not-matter")
    with pytest.raises(RuntimeError, match="connect"):
        _ = client.raw  # connect() not called
