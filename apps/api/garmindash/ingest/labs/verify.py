"""Confidence blend, HITL routing, and status lifecycle (ARCHITECTURE §7.5).

Everything here is PURE and unit-tested. Confidence is MULTI-SIGNAL, never token-
logprob-based. The three-bucket router and the FHIR ``Observation.status``
lifecycle enforce the trend-safety invariant: only ``final``/``amended``/
``corrected`` values may move a trendline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

import structlog

log = structlog.get_logger(__name__)

# Routing thresholds (safety-critical; configurable per-analyte upstream).
AUTO_FINAL_THRESHOLD = 0.95
REVIEW_THRESHOLD = 0.70

# Weighted multi-signal blend. Weights sum to 1.0. model_self is the LLM's own
# per-analyte confidence; the rest are deterministic gate signals.
_SIGNAL_WEIGHTS: dict[str, float] = {
    "model_self": 0.30,
    "loinc_match": 0.25,
    "ucum_valid": 0.15,
    "range_plausible": 0.15,
    "ocr_clean": 0.10,
    "multi_pass_agreement": 0.05,
}

# Hard gates: any failing hard gate forces the manual bucket regardless of score.
HARD_GATES = ("loinc_match", "ucum_valid", "range_plausible")


class ReviewBucket(str, Enum):
    """Three-bucket routing outcome."""

    AUTO_FINAL = "auto-final"
    REVIEW = "review"
    MANUAL = "needs-manual"

    def __str__(self) -> str:  # pragma: no cover - convenience
        return self.value


@dataclass(frozen=True)
class ConfidenceResult:
    """Computed confidence + the signals that produced it (stored as jsonb)."""

    gd_confidence: float
    signals: dict[str, float]
    bucket: ReviewBucket
    hard_gate_failed: bool
    failed_signals: tuple[str, ...] = field(default_factory=tuple)


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def gd_confidence(signals: dict[str, float | bool]) -> float:
    """Weighted multi-signal confidence blend in [0, 1] (PURE).

    Each signal is coerced to [0, 1] (booleans -> 0.0/1.0). Missing signals are
    treated as 0.0 (absent evidence never inflates confidence). The blend is the
    weighted average over :data:`_SIGNAL_WEIGHTS`; renormalized by the total
    weight of the signals actually supplied so an omitted optional signal doesn't
    silently cap the score.
    """
    total_w = 0.0
    acc = 0.0
    for name, weight in _SIGNAL_WEIGHTS.items():
        if name not in signals:
            continue
        val = signals[name]
        val = 1.0 if val is True else 0.0 if val is False else float(val)
        acc += weight * _clamp01(val)
        total_w += weight
    if total_w == 0.0:
        return 0.0
    return _clamp01(acc / total_w)


def _hard_gate_failed(signals: dict[str, float | bool]) -> tuple[bool, tuple[str, ...]]:
    failed: list[str] = []
    for gate in HARD_GATES:
        val = signals.get(gate, 0.0)
        passed = val is True or (val is not False and float(val) >= 1.0)
        if not passed:
            failed.append(gate)
    return (len(failed) > 0, tuple(failed))


def route(signals: dict[str, float | bool]) -> ConfidenceResult:
    """Compute confidence and the three-bucket routing decision (PURE).

    * ``>= 0.95`` AND all hard gates pass -> ``AUTO_FINAL``.
    * ``0.70-0.95`` OR any soft-gate fail (score < 0.95 but no hard-gate fail) ->
      ``REVIEW``.
    * ``< 0.70`` OR any hard-gate fail -> ``MANUAL``.
    """
    conf = gd_confidence(signals)
    hard_failed, failed_gates = _hard_gate_failed(signals)

    if hard_failed or conf < REVIEW_THRESHOLD:
        bucket = ReviewBucket.MANUAL
    elif conf >= AUTO_FINAL_THRESHOLD:
        bucket = ReviewBucket.AUTO_FINAL
    else:
        bucket = ReviewBucket.REVIEW

    coerced = {
        k: (1.0 if v is True else 0.0 if v is False else float(v))
        for k, v in signals.items()
    }
    return ConfidenceResult(
        gd_confidence=round(conf, 4),
        signals=coerced,
        bucket=bucket,
        hard_gate_failed=hard_failed,
        failed_signals=failed_gates,
    )


# --------------------------------------------------------------------------- #
# FHIR Observation.status lifecycle.
# --------------------------------------------------------------------------- #
class Status(str, Enum):
    """FHIR R4 Observation.status subset we use."""

    REGISTERED = "registered"
    PRELIMINARY = "preliminary"
    FINAL = "final"
    AMENDED = "amended"
    CORRECTED = "corrected"
    CANCELLED = "cancelled"
    ENTERED_IN_ERROR = "entered-in-error"
    UNKNOWN = "unknown"

    def __str__(self) -> str:  # pragma: no cover - convenience
        return self.value


# Statuses whose values are allowed to move a trendline (DB-layer invariant).
TREND_STATUSES = frozenset({Status.FINAL, Status.AMENDED, Status.CORRECTED})

# Allowed transitions. preliminary -> final (auto or human approve); final ->
# amended/corrected (edit) ; any active -> entered-in-error (reject, soft delete).
_TRANSITIONS: dict[Status, frozenset[Status]] = {
    Status.REGISTERED: frozenset({Status.PRELIMINARY, Status.CANCELLED, Status.ENTERED_IN_ERROR}),
    Status.PRELIMINARY: frozenset({Status.FINAL, Status.CANCELLED, Status.ENTERED_IN_ERROR}),
    Status.FINAL: frozenset({Status.AMENDED, Status.CORRECTED, Status.ENTERED_IN_ERROR}),
    Status.AMENDED: frozenset({Status.CORRECTED, Status.AMENDED, Status.ENTERED_IN_ERROR}),
    Status.CORRECTED: frozenset({Status.AMENDED, Status.CORRECTED, Status.ENTERED_IN_ERROR}),
    Status.CANCELLED: frozenset({Status.ENTERED_IN_ERROR}),
    Status.ENTERED_IN_ERROR: frozenset(),
    Status.UNKNOWN: frozenset({Status.PRELIMINARY, Status.FINAL, Status.ENTERED_IN_ERROR}),
}


def _as_status(s: Status | str) -> Status:
    return s if isinstance(s, Status) else Status(s)


def can_transition(current: Status | str, target: Status | str) -> bool:
    """True if ``current -> target`` is a permitted lifecycle transition (PURE)."""
    return _as_status(target) in _TRANSITIONS[_as_status(current)]


def transition(current: Status | str, target: Status | str) -> Status:
    """Apply a lifecycle transition, raising ``ValueError`` on an illegal move.

    entered-in-error is terminal (soft delete; audit preserved, never hard-
    deleted). Editing a ``final`` value yields ``amended`` (sub-code
    ``corrected``) — callers wire the ``derivedFrom``/``replaces`` link.
    """
    cur, tgt = _as_status(current), _as_status(target)
    if tgt not in _TRANSITIONS[cur]:
        raise ValueError(f"illegal status transition {cur.value} -> {tgt.value}")
    return tgt


def initial_status(bucket: ReviewBucket) -> Status:
    """Map a routing bucket to the row's initial FHIR status.

    AUTO_FINAL flips straight to ``final``; everything else starts ``preliminary``
    (unverified) and waits in the review/manual queue.
    """
    return Status.FINAL if bucket is ReviewBucket.AUTO_FINAL else Status.PRELIMINARY


def moves_trend(status: Status | str) -> bool:
    """Trend-safety invariant: may this status' value feed trend queries? (PURE)."""
    return _as_status(status) in TREND_STATUSES
