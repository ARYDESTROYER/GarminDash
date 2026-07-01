"""Sleep analytics: efficiency, stage proportions, timing consistency, SRI.

Key rules from design/analytics.md:

* Garmin has NO total-sleep field. TST = deep + light + rem seconds.
  awake + unmeasurable belong to TIB only and are excluded from TST.
  TIB = sleepEnd - sleepStart. Sleep efficiency = TST / TIB * 100.
* Timing-consistency SD (onset, wake, midpoint) uses CIRCULAR statistics
  (atan2 of averaged sin/cos over a 24h clock) to avoid the midnight-wrap bug.
  Never arithmetic SD on clock times.
* Sleep Regularity Index (Phillips/Windred) on a 30s-epoch binary sleep/wake
  vector aligned to LOCAL midnight, exact 24h-lag delta match over consecutive
  day-pairs, excluding day-pairs with < 0.66 valid fraction (GGIR rule),
  requiring >= 7 days. Range is -100..100 and MUST NOT be clamped at 0.

Pure python only -- no heavy imports at module top.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from garmindash.logging import get_logger

log = get_logger(__name__)

EPOCH_SECONDS = 30
EPOCHS_PER_DAY = 86_400 // EPOCH_SECONDS  # 2880
SECONDS_PER_DAY = 86_400

SRI_MIN_DAYS = 7
SRI_VALID_FRACTION = 0.66

# Adult stage reference bands (% of TST) for band classification / caveats.
STAGE_REFERENCE = {
    "deep": (13.0, 23.0),
    "rem": (20.0, 25.0),
    "light": (45.0, 55.0),
}


@dataclass(frozen=True)
class SleepStages:
    """One night's stage seconds. ``total`` is derived, never trusted from source."""

    deep_s: float
    light_s: float
    rem_s: float
    awake_s: float = 0.0
    unmeasurable_s: float = 0.0

    @property
    def tst_s(self) -> float:
        """Total sleep time = deep + light + rem (awake/unmeasurable excluded)."""
        return self.deep_s + self.light_s + self.rem_s


@dataclass(frozen=True)
class SleepSummary:
    """Derived per-night sleep metrics."""

    tst_s: float
    tib_s: float
    efficiency_pct: float | None
    stage_proportions: dict[str, float]


def sleep_efficiency(tst_s: float, tib_s: float) -> float | None:
    """TST / TIB * 100 (percent). None if TIB is non-positive."""
    if tib_s <= 0:
        return None
    return tst_s / tib_s * 100.0


def stage_proportions(stages: SleepStages) -> dict[str, float]:
    """Fraction (percent) of TST spent in each stage. Empty if TST is zero."""
    tst = stages.tst_s
    if tst <= 0:
        return {}
    return {
        "deep": stages.deep_s / tst * 100.0,
        "light": stages.light_s / tst * 100.0,
        "rem": stages.rem_s / tst * 100.0,
    }


def summarize_night(stages: SleepStages, tib_s: float) -> SleepSummary:
    """Build a :class:`SleepSummary` for one night."""
    tst = stages.tst_s
    return SleepSummary(
        tst_s=tst,
        tib_s=tib_s,
        efficiency_pct=sleep_efficiency(tst, tib_s),
        stage_proportions=stage_proportions(stages),
    )


# --- Circular statistics for clock-time consistency -----------------------


def _to_radians(seconds_into_day: float) -> float:
    """Map a within-day time (seconds) onto the [0, 2pi) clock circle."""
    frac = (seconds_into_day % SECONDS_PER_DAY) / SECONDS_PER_DAY
    return frac * 2.0 * math.pi


def circular_mean_seconds(times_s: list[float]) -> float | None:
    """Circular mean of within-day clock times (seconds since local midnight).

    Returns seconds into day in ``[0, 86400)``. None for empty input or when the
    resultant vector is degenerate (uniformly spread) so no mean direction exists.
    """
    if not times_s:
        return None
    sin_sum = math.fsum(math.sin(_to_radians(t)) for t in times_s)
    cos_sum = math.fsum(math.cos(_to_radians(t)) for t in times_s)
    if abs(sin_sum) < 1e-12 and abs(cos_sum) < 1e-12:
        return None
    angle = math.atan2(sin_sum, cos_sum)
    if angle < 0:
        angle += 2.0 * math.pi
    return angle / (2.0 * math.pi) * SECONDS_PER_DAY


def circular_sd_seconds(times_s: list[float]) -> float | None:
    """Circular standard deviation (seconds) of within-day clock times.

    Uses ``SD = sqrt(-2 * ln(R))`` where R is the mean resultant length, scaled
    from radians back to seconds. None for fewer than 2 points or degenerate R.
    """
    n = len(times_s)
    if n < 2:
        return None
    sin_sum = math.fsum(math.sin(_to_radians(t)) for t in times_s)
    cos_sum = math.fsum(math.cos(_to_radians(t)) for t in times_s)
    r = math.hypot(sin_sum, cos_sum) / n
    if r <= 0:
        return None
    r = min(r, 1.0)
    sd_rad = math.sqrt(-2.0 * math.log(r))
    return sd_rad / (2.0 * math.pi) * SECONDS_PER_DAY


@dataclass(frozen=True)
class TimingConsistency:
    """Circular-SD timing consistency for onset / wake / midpoint (seconds)."""

    onset_sd_s: float | None
    wake_sd_s: float | None
    midpoint_sd_s: float | None
    n_nights: int


def _midpoint_seconds(onset_s: float, duration_s: float) -> float:
    """Sleep midpoint clock time = onset + half the sleep duration, wrapped."""
    return (onset_s + duration_s / 2.0) % SECONDS_PER_DAY


def timing_consistency(
    onsets_s: list[float],
    wakes_s: list[float],
    durations_s: list[float],
) -> TimingConsistency:
    """Circular-SD consistency of onset, wake, and midpoint over a window.

    All inputs are aligned per-night lists (seconds since local midnight;
    durations in seconds). Midpoint is derived from onset + duration/2.
    """
    n = min(len(onsets_s), len(wakes_s), len(durations_s))
    midpoints = [_midpoint_seconds(onsets_s[i], durations_s[i]) for i in range(n)]
    return TimingConsistency(
        onset_sd_s=circular_sd_seconds(onsets_s),
        wake_sd_s=circular_sd_seconds(wakes_s),
        midpoint_sd_s=circular_sd_seconds(midpoints),
        n_nights=n,
    )


# --- Sleep Regularity Index ------------------------------------------------


@dataclass(frozen=True)
class SriResult:
    """Sleep Regularity Index over a set of days. ``sri`` in [-100, 100]."""

    sri: float | None
    n_day_pairs: int
    n_days: int
    ready: bool


def _valid_fraction(day: list[int | None]) -> float:
    if not day:
        return 0.0
    valid = sum(1 for v in day if v is not None)
    return valid / len(day)


def sleep_regularity_index(
    day_vectors: list[list[int | None]],
    *,
    min_days: int = SRI_MIN_DAYS,
    valid_fraction: float = SRI_VALID_FRACTION,
) -> SriResult:
    """Sleep Regularity Index (Phillips/Windred).

    ``day_vectors`` is a list of per-day binary sleep(1)/wake(0) vectors of equal
    length (ideally :data:`EPOCHS_PER_DAY` 30s epochs) aligned to local midnight.
    ``None`` marks an invalid/missing epoch.

    SRI = -100 + (200 / (M * (N-1))) * sum over consecutive day-pairs of the count
    of epochs where the state matches at the exact 24h lag. Day-pairs where either
    day has valid fraction < ``valid_fraction`` are excluded. Requires
    ``min_days`` valid days. Range [-100, 100], never clamped at 0.
    """
    if len(day_vectors) < 2:
        return SriResult(sri=None, n_day_pairs=0, n_days=len(day_vectors), ready=False)

    lengths = {len(d) for d in day_vectors}
    if len(lengths) != 1:
        raise ValueError("all day vectors must be the same length")
    m_epochs = lengths.pop()
    if m_epochs == 0:
        return SriResult(sri=None, n_day_pairs=0, n_days=len(day_vectors), ready=False)

    n_valid_days = sum(1 for d in day_vectors if _valid_fraction(d) >= valid_fraction)
    if n_valid_days < min_days:
        log.debug("sri.insufficient_days", valid_days=n_valid_days, need=min_days)
        return SriResult(
            sri=None,
            n_day_pairs=0,
            n_days=len(day_vectors),
            ready=False,
        )

    match_total = 0
    epoch_pair_total = 0
    n_pairs = 0
    for i in range(len(day_vectors) - 1):
        a, b = day_vectors[i], day_vectors[i + 1]
        if _valid_fraction(a) < valid_fraction or _valid_fraction(b) < valid_fraction:
            continue
        n_pairs += 1
        for j in range(m_epochs):
            if a[j] is None or b[j] is None:
                continue
            epoch_pair_total += 1
            if a[j] == b[j]:
                match_total += 1

    if n_pairs == 0 or epoch_pair_total == 0:
        return SriResult(sri=None, n_day_pairs=0, n_days=len(day_vectors), ready=False)

    # Probability-of-match form, robust to missing epochs, then scale to [-100,100].
    p_match = match_total / epoch_pair_total
    sri = -100.0 + 200.0 * p_match
    return SriResult(
        sri=sri,
        n_day_pairs=n_pairs,
        n_days=len(day_vectors),
        ready=True,
    )
