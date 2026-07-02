"""Unit tests for the run_sync orchestrator (fake client/session — no network/DB).

Covers: dry-run point collection across ALL metric endpoints, per-endpoint
watermark advance/blocking, the 429 stop-everything policy, persistence wiring
through repository.observations.upsert_points, and the ENABLE_SYNC=false gate
of the ``python -m garmindash.ingest.garmin.sync`` cron entry point.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from garmindash.ingest.garmin import sync
from garmindash.ingest.garmin.endpoints import (
    METHOD_MAP,
    NON_METRIC_ENDPOINTS,
    RANGE_ENDPOINTS,
)
from garmindash.ingest.garmin.sync import (
    InMemoryWatermarkStore,
    SyncOutcome,
    classify_error,
    run_sync,
)

_FIX = Path(__file__).resolve().parents[1] / "fixtures" / "garmin"

TODAY = date(2026, 7, 2)
YESTERDAY = TODAY - timedelta(days=1)

_FIXTURE_BY_ENDPOINT: dict[str, str] = {
    "sleep": "sleep.json",
    "hrv": "hrv.json",
    "stress": "stress.json",
    "spo2": "spo2.json",
    "heart_rates": "heart_rates.json",
    "respiration": "respiration.json",
    "hydration": "hydration.json",
    "menstrual": "menstrual.json",
    "training_readiness": "training_readiness.json",
    "training_status": "training_status.json",
    "max_metrics": "max_metrics.json",
    "user_summary": "user_summary.json",
    "body_battery": "body_battery.json",
    "daily_steps": "steps.json",
    "endurance_score": "endurance_score.json",
    "hill_score": "hill_score.json",
    "activities_by_date": "activities.json",
}


class FakeClient:
    """Returns fixture payloads for every logical endpoint; records calls."""

    def __init__(
        self,
        *,
        fail_endpoints: dict[str, Exception] | None = None,
        empty_endpoints: set[str] | None = None,
    ) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.fail_endpoints = fail_endpoints or {}
        self.empty_endpoints = empty_endpoints or set()

    def call(self, logical: str, *args: Any) -> Any:
        self.calls.append((logical, args))
        if logical in self.fail_endpoints:
            raise self.fail_endpoints[logical]
        if logical in self.empty_endpoints:
            return [] if logical in RANGE_ENDPOINTS else {}
        # body_composition has no dedicated connect fixture; serve one biometrics row.
        if logical == "body_composition":
            return json.loads((_FIX / "biometrics.json").read_text())[0]
        return json.loads((_FIX / _FIXTURE_BY_ENDPOINT[logical]).read_text())


class RateLimit429(Exception):
    pass


class GarminConnectTooManyRequestsError(Exception):
    pass


def _run(**kwargs: Any) -> sync.SyncReport:
    return asyncio.run(run_sync(today=TODAY, **kwargs))


# --------------------------------------------------------------------------- dry run
def test_dry_run_fetches_every_metric_endpoint_and_returns_points() -> None:
    client = FakeClient()
    report = _run(client=client)

    called = {name for name, _ in client.calls}
    assert called == set(METHOD_MAP) - NON_METRIC_ENDPOINTS
    assert "download_activity" not in called

    assert report.total_points > 0
    assert report.points, "dry run must return the mapped points"
    assert report.total_points == len(report.points)
    keys = {p.metric_key for p in report.points}
    # spot-check breadth: vitals, sleep, new endpoints all present
    for expected in (
        "garmin.sleep_total",
        "garmin.heart_rate",
        "garmin.respiration_rate",
        "garmin.hydration_intake",
        "garmin.training_effect_aerobic",
        "garmin.endurance_score",
        "garmin.hill_score",
        "garmin.menstrual_cycle_day",
        "garmin.training_load",
        "garmin.vo2max_cycling",
    ):
        assert expected in keys
    assert all(p.source == "connect_api" for p in report.points)


def test_range_endpoints_called_with_chunks_and_dates_with_cdate() -> None:
    client = FakeClient()
    _run(client=client)
    by_endpoint: dict[str, list[tuple[Any, ...]]] = {}
    for name, args in client.calls:
        by_endpoint.setdefault(name, []).append(args)

    # single-date getters: one call per window day (7-day trailing window)
    assert len(by_endpoint["sleep"]) == 7
    assert by_endpoint["sleep"][0] == ((YESTERDAY - timedelta(days=6)).isoformat(),)
    # range getters: one call per <=27-day chunk (window is 7 days -> 1 call)
    assert by_endpoint["daily_steps"] == [
        ((YESTERDAY - timedelta(days=6)).isoformat(), YESTERDAY.isoformat())
    ]


# --------------------------------------------------------------------------- watermarks
def test_watermarks_advance_per_endpoint_on_success() -> None:
    store = InMemoryWatermarkStore()
    report = _run(client=FakeClient(), watermarks=store)
    marks = store.snapshot()
    assert set(marks) == set(METHOD_MAP) - NON_METRIC_ENDPOINTS
    assert all(mark == YESTERDAY for mark in marks.values())
    assert all(e.outcome in (SyncOutcome.DATA, SyncOutcome.EMPTY) for e in report.endpoints)


def test_empty_endpoint_still_advances_watermark() -> None:
    store = InMemoryWatermarkStore()
    _run(client=FakeClient(empty_endpoints={"hrv"}), watermarks=store)
    assert store.load("hrv") == YESTERDAY  # "synced, no data" advances


def test_error_blocks_only_that_endpoints_watermark() -> None:
    store = InMemoryWatermarkStore()
    client = FakeClient(fail_endpoints={"spo2": RuntimeError("transport boom")})
    report = _run(client=client, watermarks=store)

    assert store.load("spo2") is None  # blocked: retried next run
    assert store.load("sleep") == YESTERDAY  # others unaffected
    outcomes = {e.endpoint: e.outcome for e in report.endpoints}
    assert outcomes["spo2"] is SyncOutcome.ERROR
    assert not report.rate_limited


def test_429_stops_the_entire_run_immediately() -> None:
    store = InMemoryWatermarkStore()
    # endpoints run alphabetically; fail an early one and assert later ones never ran.
    client = FakeClient(
        fail_endpoints={"body_battery": GarminConnectTooManyRequestsError("429 Too Many Requests")}
    )
    report = _run(client=client, watermarks=store)

    assert report.rate_limited is True
    called = [name for name, _ in client.calls]
    assert called[-1] == "body_battery"
    assert "user_summary" not in called  # sorts after body_battery: never attempted
    assert store.load("body_battery") is None  # 429 does not advance


def test_stale_watermark_extends_window_back() -> None:
    stale = YESTERDAY - timedelta(days=20)
    store = InMemoryWatermarkStore({"sleep": stale})
    client = FakeClient()
    _run(client=client, watermarks=store)
    sleep_calls = [args for name, args in client.calls if name == "sleep"]
    assert sleep_calls[0] == (stale.isoformat(),)  # backfills from the stale mark
    assert len(sleep_calls) == 21


# --------------------------------------------------------------------------- 429 classify
def test_classify_error_variants() -> None:
    assert classify_error(GarminConnectTooManyRequestsError("x")) is SyncOutcome.RATE_LIMITED
    assert classify_error(RuntimeError("HTTP 429: slow down")) is SyncOutcome.RATE_LIMITED
    assert classify_error(RuntimeError("Too Many Requests")) is SyncOutcome.RATE_LIMITED
    assert classify_error(RuntimeError("connection reset")) is SyncOutcome.ERROR
    assert classify_error(ValueError("bad json")) is SyncOutcome.ERROR


# --------------------------------------------------------------------------- persistence
class _FakeResult:
    def __init__(self, scalar: Any = None, rowcount: int = 1) -> None:
        self._scalar = scalar
        self.rowcount = rowcount

    def scalar_one_or_none(self) -> Any:
        return self._scalar

    def scalar_one(self) -> Any:
        return self._scalar


class FakeSession:
    """Just enough AsyncSession to satisfy _raw_payload_id + upsert_points."""

    def __init__(self) -> None:
        self.statements: list[tuple[str, dict[str, Any] | None]] = []

    async def execute(self, stmt: Any, params: dict[str, Any] | None = None) -> _FakeResult:
        sql = str(stmt)
        self.statements.append((sql, params))
        if "raw_payloads" in sql:
            return _FakeResult(scalar=42)
        return _FakeResult(rowcount=1)


def test_session_mode_persists_via_upsert_and_returns_no_points() -> None:
    session = FakeSession()
    report = _run(client=FakeClient(), session=session)

    assert report.points == []  # not a dry run
    assert report.total_written == report.total_points > 0
    # One observation write (repository upsert strategy-agnostic: UPDATE or
    # INSERT) per mapped point, each anchored to the raw payload id + source.
    obs_params = [
        p
        for s, p in session.statements
        if "observation" in s and p is not None and "loinc_code" in p
    ]
    assert len(obs_params) == report.total_points
    raw_inserts = [(s, p) for s, p in session.statements if "INSERT INTO raw_payloads" in s]
    assert raw_inserts, "every endpoint batch must write a raw_payloads provenance row"
    assert all(p["raw_ingestion_id"] == 42 for p in obs_params)
    assert all(p["source"] == "connect_api" for p in obs_params)


def test_upsert_points_receives_points(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    async def fake_upsert(session: Any, points: list, **kwargs: Any) -> int:
        seen.setdefault("batches", []).append((len(points), kwargs))
        return len(points)

    import garmindash.repository.observations as obs

    monkeypatch.setattr(obs, "upsert_points", fake_upsert)
    session = FakeSession()
    report = _run(client=FakeClient(), session=session)
    assert seen["batches"], "upsert_points was never called"
    assert sum(n for n, _ in seen["batches"]) == report.total_points
    assert all(kw["user_id"] == 1 for _, kw in seen["batches"])


# --------------------------------------------------------------------------- cron entry
class _Settings:
    def __init__(self, enable_sync: bool) -> None:
        self.enable_sync = enable_sync
        self.tokenstore_path = "/data/garminconnect"


def test_main_exits_cleanly_when_sync_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    import garmindash.config as config

    monkeypatch.setattr(config, "get_settings", lambda: _Settings(enable_sync=False))
    assert sync.main() == 0  # no network, no DB, exit 0 with a log line


def test_main_runs_sync_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    import garmindash.config as config

    monkeypatch.setattr(config, "get_settings", lambda: _Settings(enable_sync=True))

    ran: dict[str, Any] = {}

    class _CM:
        async def __aenter__(self) -> FakeSession:
            return FakeSession()

        async def __aexit__(self, *exc: Any) -> bool:
            return False

    import garmindash.db.base as db_base

    monkeypatch.setattr(db_base, "get_session", lambda: _CM())

    async def fake_run_sync(**kwargs: Any) -> sync.SyncReport:
        ran.update(kwargs)
        return sync.SyncReport()

    monkeypatch.setattr(sync, "run_sync", fake_run_sync)
    assert sync.main() == 0
    assert ran["session"] is not None
    assert ran["user_id"] == 1
    assert ran["tokenstore"] == "/data/garminconnect"
