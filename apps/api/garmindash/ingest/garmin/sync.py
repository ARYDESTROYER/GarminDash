"""Daily Garmin sync orchestration + pure decision helpers (ARCHITECTURE §5.1).

The pure helpers — :func:`compute_sync_window`, :func:`should_advance_watermark`,
:func:`backoff_next`, :func:`classify_error` — encode the watermark /
trailing-window / 429 circuit-breaker policy and carry NO heavy imports, so they
are unit-tested directly.

:func:`run_sync` orchestrates one full pass: for EVERY metric endpoint in
``endpoints.METHOD_MAP`` (minus :data:`~garmindash.ingest.garmin.endpoints.
NON_METRIC_ENDPOINTS`) it computes a per-endpoint window from that endpoint's
watermark, fetches (single-date getters per day; range getters per <=27-day
chunk), maps the JSON through :data:`mappers.MATRIX`, and

* with an ``AsyncSession`` provided, PERSISTS via
  :func:`garmindash.repository.observations.upsert_points` (a ``raw_payloads``
  provenance row is written first — the observation FK is NOT NULL);
* with ``session=None`` runs a **dry run** that returns every mapped point.

Watermarks go through the :class:`WatermarkStore` seam. The repository layer has
NO ``sync_state`` helpers yet (the ``sync_state`` table exists in db/models.py
but nothing reads/writes it), so the default store is in-memory per run; a
DB-backed store drops into the same two-method protocol without touching this
module's logic.

Run as a module (``python -m garmindash.ingest.garmin.sync``, the supercronic
entry point) it performs one full sync against ``DATABASE_URL`` and exits 0,
honoring ``ENABLE_SYNC=false`` by logging and exiting cleanly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import Enum
from typing import TYPE_CHECKING, Any, Protocol

import structlog

if TYPE_CHECKING:
    from garmindash.normalize.normalizer import NormalizedPoint

log = structlog.get_logger(__name__)

# Trailing re-fetch window: re-pull the last N days every run because the device
# day + Body Battery/steps/sleep keep updating after local midnight.
TRAILING_WINDOW_DAYS = 7

# Garmin range API caps at 28 days/request; we chunk to <=27 to stay under it.
MAX_CHUNK_DAYS = 27

# 429 backoff schedule: first hit 24h, then double, capped at 48h.
BACKOFF_START = timedelta(hours=24)
BACKOFF_CAP = timedelta(hours=48)

# Circuit opens after this many consecutive credential-login failures.
LOGIN_FAILURE_CIRCUIT_THRESHOLD = 2


class SyncOutcome(str, Enum):
    """Result of pulling a single date/window (drives watermark advance)."""

    DATA = "data"  # success, at least one point
    EMPTY = "empty"  # success, no data ("synced, no data")
    RATE_LIMITED = "rate_limited"  # 429 — STOP, back off, do not advance
    ERROR = "error"  # transport/auth error — retry, do not advance


@dataclass(frozen=True)
class SyncWindow:
    """The set of local dates a run will (re)fetch, inclusive."""

    start: date
    end: date

    def dates(self) -> list[date]:
        """Materialize every date in ``[start, end]`` inclusive."""
        if self.start > self.end:
            return []
        span = (self.end - self.start).days
        return [self.start + timedelta(days=i) for i in range(span + 1)]

    def chunks(self, max_days: int = MAX_CHUNK_DAYS) -> list[tuple[date, date]]:
        """Split into ``<= max_days`` inclusive sub-ranges for range getters."""
        if self.start > self.end:
            return []
        if max_days < 1:
            raise ValueError("max_days must be >= 1")
        out: list[tuple[date, date]] = []
        cur = self.start
        while cur <= self.end:
            chunk_end = min(cur + timedelta(days=max_days - 1), self.end)
            out.append((cur, chunk_end))
            cur = chunk_end + timedelta(days=1)
        return out


def compute_sync_window(
    watermark: date | None,
    today: date,
    *,
    trailing_days: int = TRAILING_WINDOW_DAYS,
) -> SyncWindow:
    """Compute the local-date window to (re)fetch this run.

    Policy (§5.1):

    * The end is **yesterday** — never finalize "today" (the device day only
      closes after local midnight and keeps updating).
    * The start is the earlier of the watermark and a trailing ``trailing_days``
      window ending at yesterday, so late/partial Garmin syncs are absorbed.
    * With no watermark (first run) we still only go back the trailing window
      (a bulk backfill is the GDPR importer's job, not the daily sync's).

    If ``today`` is the epoch's first day such that yesterday precedes any sane
    start, an empty window (start > end) is returned and the run is a no-op.
    """
    if trailing_days < 1:
        raise ValueError("trailing_days must be >= 1")
    yesterday = today - timedelta(days=1)
    trailing_start = yesterday - timedelta(days=trailing_days - 1)

    # First run has no watermark: only go back the trailing window (bulk backfill
    # is the GDPR importer's job). With a watermark, re-fetch from it forward but
    # never later than the trailing-window start, so we always cover >= 7 days.
    start = trailing_start if watermark is None else min(watermark, trailing_start)
    return SyncWindow(start=start, end=yesterday)


def should_advance_watermark(outcome: SyncOutcome) -> bool:
    """Watermark advances on success-with-data AND success-empty only.

    Transport/auth errors and 429 leave the watermark unadvanced so the date is
    retried next run.
    """
    return outcome in (SyncOutcome.DATA, SyncOutcome.EMPTY)


def next_watermark(current: date | None, window: SyncWindow, outcome: SyncOutcome) -> date | None:
    """New watermark after processing ``window`` with ``outcome``.

    Advances to ``window.end`` on DATA/EMPTY; otherwise returns ``current``
    unchanged. Never moves the watermark backwards.
    """
    if not should_advance_watermark(outcome):
        return current
    if current is None:
        return window.end
    return max(current, window.end)


def backoff_next(
    consecutive_429: int, *, start: timedelta = BACKOFF_START, cap: timedelta = BACKOFF_CAP
) -> timedelta:
    """Exponential 429 backoff duration for the Nth (1-based) consecutive 429.

    ``start`` (24h) doubled each additional consecutive 429, capped at ``cap``
    (48h). ``consecutive_429 <= 1`` -> ``start``.
    """
    if consecutive_429 < 1:
        consecutive_429 = 1
    # Cap the exponent so a large failure count can't overflow timedelta: once
    # start * 2**k would reach/exceed cap we already return cap anyway.
    if start >= cap:
        return cap
    max_doublings = 1
    while start * (2**max_doublings) < cap:
        max_doublings += 1
    exponent = min(consecutive_429 - 1, max_doublings)
    duration = start * (2**exponent)
    return min(duration, cap)


def backoff_until(now: datetime, consecutive_429: int, **kwargs: timedelta) -> datetime:
    """Absolute UTC instant to resume after a 429 (``now + backoff_next``)."""
    return now + backoff_next(consecutive_429, **kwargs)


def circuit_should_open(consecutive_login_failures: int) -> bool:
    """True once consecutive credential-login failures hit the threshold."""
    return consecutive_login_failures >= LOGIN_FAILURE_CIRCUIT_THRESHOLD


def utcnow() -> datetime:
    """Timezone-aware current UTC instant (single seam for testing)."""
    return datetime.now(UTC)


def classify_error(exc: BaseException) -> SyncOutcome:
    """Classify a fetch exception: 429 -> RATE_LIMITED, anything else -> ERROR.

    garminconnect raises ``GarminConnectTooManyRequestsError`` on 429; that class
    is import-guarded (py>=3.12 extra), so detection is structural — exception
    type name or a 429 marker in the message — never an import.
    """
    name = type(exc).__name__
    text = str(exc)
    if "TooManyRequests" in name or "429" in text or "Too Many Requests" in text:
        return SyncOutcome.RATE_LIMITED
    return SyncOutcome.ERROR


# ---------------------------------------------------------------------------
# Watermark store seam
# ---------------------------------------------------------------------------
class WatermarkStore(Protocol):
    """Per-endpoint watermark persistence seam.

    The repository layer exposes NO ``sync_state`` helpers yet (the table exists
    in db/models.py only), so callers get :class:`InMemoryWatermarkStore` by
    default; a DB-backed implementation slots in behind this same protocol.
    """

    def load(self, endpoint: str) -> date | None:  # pragma: no cover - protocol
        ...

    def store(self, endpoint: str, watermark: date | None) -> None:  # pragma: no cover
        ...


class InMemoryWatermarkStore:
    """Dict-backed watermark store (default; survives only the process)."""

    def __init__(self, initial: dict[str, date] | None = None) -> None:
        self._marks: dict[str, date] = dict(initial or {})

    def load(self, endpoint: str) -> date | None:
        return self._marks.get(endpoint)

    def store(self, endpoint: str, watermark: date | None) -> None:
        if watermark is not None:
            self._marks[endpoint] = watermark

    def snapshot(self) -> dict[str, date]:
        return dict(self._marks)


# ---------------------------------------------------------------------------
# Run report
# ---------------------------------------------------------------------------
@dataclass
class EndpointSync:
    """Outcome of syncing one logical endpoint over its window."""

    endpoint: str
    outcome: SyncOutcome
    point_count: int
    written: int
    watermark: date | None


@dataclass
class SyncReport:
    """Aggregate result of one :func:`run_sync` pass."""

    endpoints: list[EndpointSync] = field(default_factory=list)
    points: list[NormalizedPoint] = field(default_factory=list)  # dry-run only
    total_points: int = 0
    total_written: int = 0
    rate_limited: bool = False


# ---------------------------------------------------------------------------
# Persistence (heavy imports kept inside; unit suite exercises via fakes)
# ---------------------------------------------------------------------------
async def _raw_payload_id(
    session: Any, *, endpoint: str, source_date: date, payloads: list[Any]
) -> int:
    """Insert (or find) the ``raw_payloads`` provenance row for this fetch.

    ``observation.raw_ingestion_id`` is a NOT NULL FK, so every upsert batch is
    anchored to the raw JSON that produced it (lossless replay, §4.7). Dedup is
    ``ON CONFLICT (content_hash) DO NOTHING`` + a follow-up SELECT.
    """
    import hashlib
    import json

    from sqlalchemy import text as _text

    body = json.dumps(
        {"endpoint": endpoint, "source_date": source_date.isoformat(), "payloads": payloads},
        sort_keys=True,
        default=str,
    )
    content_hash = hashlib.sha256(body.encode("utf-8")).digest()
    inserted = await session.execute(
        _text(
            "INSERT INTO raw_payloads (content_hash, metric, source_date, source, payload_json) "
            "VALUES (:hash, :metric, :source_date, 'connect_api', CAST(:payload AS jsonb)) "
            "ON CONFLICT (content_hash) DO NOTHING RETURNING id"
        ),
        {"hash": content_hash, "metric": endpoint, "source_date": source_date, "payload": body},
    )
    raw_id = inserted.scalar_one_or_none()
    if raw_id is not None:
        return int(raw_id)
    existing = await session.execute(
        _text("SELECT id FROM raw_payloads WHERE content_hash = :hash"),
        {"hash": content_hash},
    )
    return int(existing.scalar_one())


async def _persist_endpoint(
    session: Any,
    *,
    endpoint: str,
    points: list[NormalizedPoint],
    payloads: list[Any],
    window_end: date,
    user_id: int,
) -> int:
    """Persist one endpoint's mapped points behind their raw-payload provenance row."""
    from garmindash.repository.observations import upsert_points

    raw_id = await _raw_payload_id(
        session, endpoint=endpoint, source_date=window_end, payloads=payloads
    )
    return await upsert_points(session, points, user_id=user_id, raw_ingestion_id=raw_id)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def _sleep_between_calls(seconds: float) -> None:
    """Space consecutive Garmin calls (0.5-1s in production; 0 in tests)."""
    if seconds > 0:
        import time

        time.sleep(seconds)


async def run_sync(
    *,
    tokenstore: str | None = None,
    user_id: int = 1,
    today: date | None = None,
    client: Any | None = None,
    session: Any | None = None,
    watermarks: WatermarkStore | None = None,
    spacing_seconds: float = 0.0,
) -> SyncReport:
    """Run one full sync pass over every metric endpoint.

    * ``client`` — injectable object with ``call(logical, *args)``; when ``None``
      a resume-only :class:`GarminClient` is constructed from ``tokenstore``.
    * ``session`` — async DB session; when provided, points are persisted via
      ``repository.observations.upsert_points`` (caller owns commit). When
      ``None`` the run is a dry run and the mapped points are returned on the
      report.
    * ``watermarks`` — :class:`WatermarkStore`; defaults to a fresh in-memory
      store (i.e. the trailing-window policy alone decides the window).

    Policy: per-endpoint watermark -> :func:`compute_sync_window`; watermark
    advances on DATA/EMPTY only; a 429 anywhere STOPS the whole run immediately
    (multi-day per-account backpressure — never "try the next endpoint"); any
    other per-endpoint error is logged, blocks that endpoint's watermark, and
    the run continues.
    """
    from garmindash.ingest.garmin import mappers
    from garmindash.ingest.garmin.endpoints import (
        METHOD_MAP,
        NON_METRIC_ENDPOINTS,
        RANGE_ENDPOINTS,
        GarminAuthError,
    )

    day = today or utcnow().date()
    store: WatermarkStore = watermarks if watermarks is not None else InMemoryWatermarkStore()

    if client is None:  # pragma: no cover - network path, integration-only
        from garmindash.ingest.garmin.endpoints import GarminClient

        if tokenstore is None:
            raise ValueError("run_sync requires either a client or a tokenstore")
        client = GarminClient(tokenstore=tokenstore)
        try:
            client.connect()
        except GarminAuthError:
            log.error("garmin_sync_reauth_required", user_id=user_id)
            raise

    report = SyncReport()
    endpoints = sorted(set(METHOD_MAP) - NON_METRIC_ENDPOINTS)
    for endpoint in endpoints:
        mapper = mappers.MATRIX[endpoint]
        watermark = store.load(endpoint)
        window = compute_sync_window(watermark, day)
        points: list[NormalizedPoint] = []
        payloads: list[Any] = []
        outcome = SyncOutcome.EMPTY
        try:
            if endpoint in RANGE_ENDPOINTS:
                for lo, hi in window.chunks():
                    payload = client.call(endpoint, lo.isoformat(), hi.isoformat())
                    _sleep_between_calls(spacing_seconds)
                    payloads.append(payload)
                    points.extend(mapper(payload or [], source="connect_api"))
            else:
                for cal in window.dates():
                    payload = client.call(endpoint, cal.isoformat())
                    _sleep_between_calls(spacing_seconds)
                    payloads.append(payload)
                    points.extend(mapper(payload or {}, source="connect_api"))
            outcome = SyncOutcome.DATA if points else SyncOutcome.EMPTY
        except Exception as exc:  # noqa: BLE001 - classified, logged, policy-driven
            outcome = classify_error(exc)
            log.warning(
                "garmin_sync_endpoint_failed",
                endpoint=endpoint,
                outcome=outcome.value,
                error=str(exc),
            )

        written = 0
        if outcome in (SyncOutcome.DATA, SyncOutcome.EMPTY):
            if session is not None and points:
                written = await _persist_endpoint(
                    session,
                    endpoint=endpoint,
                    points=points,
                    payloads=payloads,
                    window_end=window.end,
                    user_id=user_id,
                )
            elif session is None:
                report.points.extend(points)

        new_mark = next_watermark(watermark, window, outcome)
        store.store(endpoint, new_mark)
        report.endpoints.append(
            EndpointSync(
                endpoint=endpoint,
                outcome=outcome,
                point_count=len(points),
                written=written,
                watermark=new_mark,
            )
        )
        report.total_points += len(points)
        report.total_written += written
        log.info(
            "garmin_sync_endpoint",
            endpoint=endpoint,
            window_start=window.start.isoformat(),
            window_end=window.end.isoformat(),
            outcome=outcome.value,
            point_count=len(points),
            written=written,
            watermark=new_mark.isoformat() if new_mark else None,
        )

        if outcome is SyncOutcome.RATE_LIMITED:
            # 429 is per-account, multi-day backpressure: STOP the entire run.
            report.rate_limited = True
            log.error("garmin_sync_rate_limited_stop", endpoint=endpoint)
            break

    log.info(
        "garmin_sync_done",
        user_id=user_id,
        endpoints=len(report.endpoints),
        total_points=report.total_points,
        total_written=report.total_written,
        rate_limited=report.rate_limited,
        dry_run=session is None,
    )
    return report


# ---------------------------------------------------------------------------
# Cron entry point: python -m garmindash.ingest.garmin.sync
# ---------------------------------------------------------------------------
def main() -> int:
    """One full sync run against ``DATABASE_URL`` (supercronic entry point).

    ``ENABLE_SYNC=false`` (the fail-closed default) exits 0 with a log line so a
    disabled deployment never hits Garmin. Heavy imports (settings, DB engine,
    garminconnect) happen only past that gate.
    """
    from garmindash.config import get_settings

    settings = get_settings()
    if not settings.enable_sync:
        log.info("garmin_sync_disabled", enable_sync=False)
        return 0

    import asyncio

    async def _run() -> SyncReport:  # pragma: no cover - network+DB wiring
        from garmindash.db.base import get_session

        async with get_session() as db_session:
            return await run_sync(
                tokenstore=str(settings.tokenstore_path),
                user_id=1,
                session=db_session,
                spacing_seconds=0.5,
            )

    report = asyncio.run(_run())
    return 2 if report.rate_limited else 0


if __name__ == "__main__":  # pragma: no cover - exercised by supercronic
    raise SystemExit(main())
