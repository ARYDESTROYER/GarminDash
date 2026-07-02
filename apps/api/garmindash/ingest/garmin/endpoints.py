"""Thin, import-guarded wrapper over python-garminconnect (ARCHITECTURE §5.1).

``garminconnect`` requires Python >=3.12 and pulls heavy transitive deps, so it
is imported lazily inside :meth:`GarminClient.connect` — nothing at module top
imports it, and the unit suite never touches it.

Auth is **resume-only**: every call constructs ``Garmin()`` with no credentials
and calls ``login(tokenstore)`` to resume from the persisted OAuth1+OAuth2 token
dir. Credential login (the one-time interactive bootstrap that writes the token
dir) lives OUTSIDE this class on purpose — we never credential-login on a
schedule (the #1 cause of multi-day 429 lockouts).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import structlog

log = structlog.get_logger(__name__)

# Logical name -> garminconnect method name. Callers use the logical name so the
# sync/mapper layers never hard-code library method strings.
#
# Every entry except NON_METRIC_ENDPOINTS has a JSON->NormalizedPoint mapper in
# ``mappers.MATRIX`` under the same logical name (bijection enforced by
# test_garmin_sync_logic). The former ``rhr`` entry (``get_rhr_day``) was
# REMOVED deliberately: resting HR already arrives via ``user_summary`` and
# ``heart_rates``, so the extra per-day call bought no data while raising the
# per-account 429 risk (design: minimize calls/run).
METHOD_MAP: dict[str, str] = {
    "sleep": "get_sleep_data",
    "hrv": "get_hrv_data",
    "stress": "get_stress_data",
    "spo2": "get_spo2_data",
    "heart_rates": "get_heart_rates",
    "respiration": "get_respiration_data",
    "hydration": "get_hydration_data",
    "menstrual": "get_menstrual_data_for_date",
    "training_readiness": "get_training_readiness",
    "training_status": "get_training_status",
    "max_metrics": "get_max_metrics",
    "user_summary": "get_user_summary",
    "body_battery": "get_body_battery",
    "body_composition": "get_body_composition",
    "daily_steps": "get_daily_steps",
    "endurance_score": "get_endurance_score",
    "hill_score": "get_hill_score",
    "lactate_threshold": "get_lactate_threshold",
    "activities_by_date": "get_activities_by_date",
    "download_activity": "download_activity",
}

# Endpoints that do NOT yield JSON metrics (no mapper, skipped by run_sync):
# ``download_activity`` returns a ZIP whose .fit is parsed by ``fit_parser``.
NON_METRIC_ENDPOINTS: frozenset[str] = frozenset({"download_activity"})

# Range getters called as ``(start_date, end_date)``; everything else is a
# single-date getter called as ``(cdate)``. Range windows must be chunked to
# <=27 days (Garmin caps range requests at 28 days).
RANGE_ENDPOINTS: frozenset[str] = frozenset({"body_battery", "daily_steps", "activities_by_date"})

# "Latest-value" getters called ONCE per run with no arguments (keyword-only
# ``latest=True`` API): the payload carries its own calendarDate.
LATEST_ENDPOINTS: frozenset[str] = frozenset({"lactate_threshold"})


class GarminAuthError(RuntimeError):
    """Raised when token-store resume login fails (re-auth required)."""


class GarminClient:
    """Resume-only garminconnect wrapper.

    Usage::

        client = GarminClient(tokenstore="/data/garminconnect")
        client.connect()                       # login(tokenstore) — no creds
        sleep = client.call("sleep", "2026-07-01")

    ``connect`` never accepts credentials; the interactive credential bootstrap
    that first writes the token dir is a separate one-shot tool.
    """

    def __init__(self, tokenstore: str, *, is_cn: bool = False) -> None:
        self.tokenstore = tokenstore
        self.is_cn = is_cn
        self._client: Any | None = None

    def connect(self) -> None:
        """Construct ``Garmin()`` (no creds) and resume from the token store.

        Import-guarded: ``garminconnect`` is imported here, not at module top.
        """
        try:
            from garminconnect import Garmin  # noqa: PLC0415
        except ImportError as exc:  # pragma: no cover - exercised only with extra
            raise RuntimeError(
                "Garmin sync requires the 'ingest' extra (garminconnect, py>=3.12). "
                "Install with: uv sync --extra ingest"
            ) from exc

        client = Garmin(is_cn=self.is_cn)
        try:
            client.login(self.tokenstore)
        except Exception as exc:  # noqa: BLE001 - normalize any login failure
            log.error("garmin_token_resume_failed", error=str(exc))
            raise GarminAuthError(
                "token-store resume login failed; interactive re-auth required"
            ) from exc
        self._client = client
        log.info("garmin_connected", tokenstore=self.tokenstore)

    @property
    def raw(self) -> Any:
        """The underlying ``Garmin`` instance (after :meth:`connect`)."""
        if self._client is None:
            raise RuntimeError("GarminClient.connect() not called")
        return self._client

    def method_for(self, logical: str) -> Callable[..., Any]:
        """Resolve a logical endpoint name to the bound garminconnect method."""
        try:
            attr = METHOD_MAP[logical]
        except KeyError as exc:
            raise KeyError(
                f"unknown garmin endpoint {logical!r}; known: {sorted(METHOD_MAP)}"
            ) from exc
        return getattr(self.raw, attr)

    def call(self, logical: str, *args: Any, **kwargs: Any) -> Any:
        """Invoke a logical endpoint by name with the given args."""
        method = self.method_for(logical)
        log.debug("garmin_call", endpoint=logical)
        return method(*args, **kwargs)
