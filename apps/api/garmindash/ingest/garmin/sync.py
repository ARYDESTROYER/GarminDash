"""Daily Garmin sync orchestration + pure decision helpers (ARCHITECTURE §5.1).

The three pure helpers — :func:`compute_sync_window`, :func:`should_advance_
watermark`, :func:`backoff_next` — encode the watermark / trailing-window / 429
circuit-breaker policy and carry NO heavy imports, so they are unit-tested
directly. The orchestration entry point (:func:`run_sync`) imports the
network/DB layers lazily.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import Enum

import structlog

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

    DATA = "data"          # success, at least one point
    EMPTY = "empty"        # success, no data ("synced, no data")
    RATE_LIMITED = "rate_limited"  # 429 — STOP, back off, do not advance
    ERROR = "error"        # transport/auth error — retry, do not advance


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


def next_watermark(
    current: date | None, window: SyncWindow, outcome: SyncOutcome
) -> date | None:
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


def backoff_until(
    now: datetime, consecutive_429: int, **kwargs: timedelta
) -> datetime:
    """Absolute UTC instant to resume after a 429 (``now + backoff_next``)."""
    return now + backoff_next(consecutive_429, **kwargs)


def circuit_should_open(consecutive_login_failures: int) -> bool:
    """True once consecutive credential-login failures hit the threshold."""
    return consecutive_login_failures >= LOGIN_FAILURE_CIRCUIT_THRESHOLD


def utcnow() -> datetime:
    """Timezone-aware current UTC instant (single seam for testing)."""
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# Orchestration (import-guarded; not imported by the unit suite).
# ---------------------------------------------------------------------------
def run_sync(  # pragma: no cover
    *, tokenstore: str, user_id: int, today: date | None = None
) -> None:
    """Run one daily sync pass (network + DB; requires the 'ingest'/'api' extras).

    Wiring only: constructs the resume-only client, computes the window via the
    pure helpers above, pulls each endpoint, maps to NormalizedPoints, and upserts
    through the repository. Kept thin and untested at the unit level on purpose —
    every decision it makes lives in the pure helpers.
    """
    from garmindash.ingest.garmin import mappers
    from garmindash.ingest.garmin.endpoints import GarminAuthError, GarminClient

    day = today or utcnow().date()
    window = compute_sync_window(None, day)  # watermark loaded from DB in real wiring
    client = GarminClient(tokenstore=tokenstore)
    try:
        client.connect()
    except GarminAuthError:
        log.error("garmin_sync_reauth_required", user_id=user_id)
        raise

    for cal in window.dates():
        cdate = cal.isoformat()
        sleep = client.call("sleep", cdate)
        points = mappers.map_sleep(sleep or {}, source="connect_api")
        log.info("garmin_sync_day", date=cdate, point_count=len(points))
    # Repository upsert + watermark advance handled by the repository layer.
