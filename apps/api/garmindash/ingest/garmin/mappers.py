"""Pure Garmin-JSON -> ``list[NormalizedPoint]`` mappers (ARCHITECTURE §5, §6.1).

This is the heavily unit-tested core of Garmin ingestion. Every function here is
a *pure* function of its JSON argument (plus a source tag): no network, no DB, no
heavy imports at module top. Each mapper:

* pulls the source-local ``calendarDate`` out of the payload (bucketing key),
* reads the relevant fields,
* drops/skips sentinels (stress ``-1``/``-2``; ``get_hrv_data`` -> ``None``;
  SpO2 / HRV nulls) rather than persisting them as ``0``/valid,
* funnels each surviving field through :func:`normalize_metric` with the correct
  :class:`~garmindash.coverage.metric_key.MetricKey`, so the LOINC/local code +
  UCUM unit come from the single coverage matrix.

Unit conversions that are *not* already gated by the coverage matrix (durations
in seconds pass through as ``s``; weight grams->kg IS gated on the weight row's
native_unit, but Garmin body-composition JSON reports grams, so we convert to kg
at this boundary before handing a canonical value to ``normalize_metric``) are
applied here explicitly and documented inline.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from typing import Any

import structlog

from garmindash.coverage.metric_key import MetricKey as K
from garmindash.normalize.normalizer import NormalizedPoint, normalize_metric

log = structlog.get_logger(__name__)

# Stress sentinels that must never be stored as a valid 0-100 score.
STRESS_NO_DATA = -1
STRESS_TOO_MUCH_MOTION = -2
_STRESS_SENTINELS = frozenset({STRESS_NO_DATA, STRESS_TOO_MUCH_MOTION})

# Grams -> kg (Garmin body-composition weight/mass are reported in grams).
_GRAMS_PER_KG = 1000.0

# HRV status label -> canonical lower-case token stored as value_text.
_HRV_STATUS_TOKENS = frozenset({"balanced", "unbalanced", "low", "poor", "no_status"})


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _parse_calendar_date(value: str | None) -> date | None:
    """Parse a Garmin ``calendarDate`` (``YYYY-MM-DD``) into a ``date``.

    Returns ``None`` (logged) for a missing / unparseable value so a malformed
    payload skips cleanly instead of raising mid-batch.
    """
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except (ValueError, TypeError):
        log.warning("garmin_bad_calendar_date", raw=value)
        return None


def _midday_utc(cal: date) -> datetime:
    """Stable UTC instant for a daily-summary row (noon UTC of the local date).

    Daily rollups have no meaningful sub-day instant; we anchor them at local
    noon-as-UTC so the deterministic Observation id is stable across re-runs and
    the row still sorts inside its ``effective_date`` bucket.
    """
    return datetime(cal.year, cal.month, cal.day, 12, 0, 0, tzinfo=UTC)


def _num(value: Any) -> float | None:
    """Coerce to float, returning ``None`` for ``None``/non-numeric."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _emit(
    points: list[NormalizedPoint],
    key: K,
    *,
    value: float | None = None,
    value_text: str | None = None,
    effective_time: datetime,
    effective_date: date,
    source: str,
) -> None:
    """Normalize one field and append it, skipping ``None`` numeric-only fields."""
    if value is None and value_text is None:
        return
    points.append(
        normalize_metric(
            key.value,
            value=value,
            value_text=value_text,
            effective_time=effective_time,
            effective_date=effective_date,
            source=source,
        )
    )


# ---------------------------------------------------------------------------
# per-payload mappers
# ---------------------------------------------------------------------------
def map_user_summary(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_user_summary`` (daily rollup: steps, calories, BB, stress, floors)."""
    points: list[NormalizedPoint] = []
    cal = _parse_calendar_date(payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)

    _emit(
        points,
        K.STEPS,
        value=_num(payload.get("totalSteps")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.FLOORS,
        value=_num(payload.get("floorsAscended")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.CALORIES_ACTIVE,
        value=_num(payload.get("activeKilocalories")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.CALORIES_TOTAL,
        value=_num(payload.get("totalKilocalories")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.CALORIES_BMR,
        value=_num(payload.get("bmrKilocalories")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.DISTANCE,
        value=_num(payload.get("totalDistanceMeters")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.INTENSITY_MIN_MODERATE,
        value=_num(payload.get("moderateIntensityMinutes")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.INTENSITY_MIN_VIGOROUS,
        value=_num(payload.get("vigorousIntensityMinutes")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.RESTING_HEART_RATE,
        value=_num(payload.get("restingHeartRate")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.BODY_BATTERY,
        value=_num(payload.get("bodyBatteryMostRecentValue")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )

    # avg all-day stress carries the -1/-2 sentinels; drop rather than store 0.
    avg_stress = _num(payload.get("averageStressLevel"))
    if avg_stress is not None and int(avg_stress) not in _STRESS_SENTINELS:
        _emit(
            points, K.STRESS, value=avg_stress, effective_time=t, effective_date=cal, source=source
        )
    return points


def map_stress(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_stress_data`` / ``get_all_day_stress`` daily average.

    Intraday ``stressValuesArray`` samples (-1/-2 sentinels) are intended for the
    TimescaleDB hypertable, not one FHIR Observation each; here we emit only the
    daily ``avgStressLevel`` summary, dropping it entirely when it is a sentinel.
    """
    points: list[NormalizedPoint] = []
    cal = _parse_calendar_date(payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)
    avg = _num(payload.get("avgStressLevel"))
    if avg is None:
        avg = _num(payload.get("averageStressLevel"))
    if avg is None or int(avg) in _STRESS_SENTINELS:
        log.debug("garmin_stress_sentinel_or_missing", calendar_date=str(cal), value=avg)
        return points
    _emit(points, K.STRESS, value=avg, effective_time=t, effective_date=cal, source=source)
    return points


def map_hrv(payload: Mapping[str, Any] | None, *, source: str) -> list[NormalizedPoint]:
    """Map ``get_hrv_data`` (may be ``None`` on unsupported device / thin baseline).

    Emits the nightly-average RMSSD (``ms``, local ``hrv#rmssd`` code — NOT LOINC
    SDNN) and the categorical HRV status. ``None`` payload -> empty list.
    """
    points: list[NormalizedPoint] = []
    if not payload:  # None or {} -> skip (unsupported / insufficient baseline)
        return points
    summary = payload.get("hrvSummary") or {}
    cal = _parse_calendar_date(summary.get("calendarDate") or payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)

    _emit(
        points,
        K.HRV_RMSSD,
        value=_num(summary.get("lastNightAvg")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )

    status = summary.get("status")
    if isinstance(status, str) and status.strip():
        token = status.strip().lower()
        if token not in _HRV_STATUS_TOKENS:
            log.info("garmin_unknown_hrv_status", status=status)
        _emit(
            points,
            K.HRV_STATUS,
            value_text=token,
            effective_time=t,
            effective_date=cal,
            source=source,
        )
    return points


def map_spo2(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_spo2_data`` daily average SpO2 (null -> skip)."""
    points: list[NormalizedPoint] = []
    cal = _parse_calendar_date(payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)
    avg = _num(payload.get("averageSpO2"))
    if avg is None:
        avg = _num(payload.get("avgSpO2"))
    _emit(points, K.SPO2, value=avg, effective_time=t, effective_date=cal, source=source)
    return points


def map_sleep(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_sleep_data`` daily summary.

    ``calendarDate`` is the WAKE/morning date (bucketing key). Durations are in
    seconds (canonical UCUM ``s``). Sleep score is proprietary (local code).
    """
    points: list[NormalizedPoint] = []
    dto = payload.get("dailySleepDTO") or payload
    cal = _parse_calendar_date(dto.get("calendarDate") or payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)

    _emit(
        points,
        K.SLEEP_TOTAL,
        value=_num(dto.get("sleepTimeSeconds")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.SLEEP_DEEP,
        value=_num(dto.get("deepSleepSeconds")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.SLEEP_LIGHT,
        value=_num(dto.get("lightSleepSeconds")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.SLEEP_REM,
        value=_num(dto.get("remSleepSeconds")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.SLEEP_AWAKE,
        value=_num(dto.get("awakeSleepSeconds")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )

    scores = dto.get("sleepScores") or {}
    overall = dto.get("overallSleepScore") or scores.get("overall") or {}
    score_val = _num(overall.get("value")) if isinstance(overall, Mapping) else _num(overall)
    _emit(
        points, K.SLEEP_SCORE, value=score_val, effective_time=t, effective_date=cal, source=source
    )
    return points


def map_body_battery(rows: Iterable[Mapping[str, Any]], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_body_battery(start,end)`` -> daily most-recent Body Battery.

    The range getter returns one dict per local day; each carries a
    ``bodyBatteryValuesArray`` of ``[epoch_ms, status, level, ...]`` samples. We
    emit one daily summary per day (the last non-null level), not one Observation
    per ~3-min sample (that intraday series belongs in the hypertable).
    """
    points: list[NormalizedPoint] = []
    for row in rows or []:
        cal = _parse_calendar_date(row.get("date") or row.get("calendarDate"))
        if cal is None:
            continue
        t = _midday_utc(cal)
        level: float | None = _num(row.get("bodyBatteryMostRecentValue"))
        if level is None:
            samples = row.get("bodyBatteryValuesArray") or []
            for sample in reversed(samples):
                if isinstance(sample, (list, tuple)) and len(sample) >= 3:
                    lv = _num(sample[2])
                    if lv is not None:
                        level = lv
                        break
        _emit(
            points, K.BODY_BATTERY, value=level, effective_time=t, effective_date=cal, source=source
        )
    return points


def map_daily_steps(rows: Iterable[Mapping[str, Any]], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_daily_steps(start,end)`` -> one STEPS point per calendar day."""
    points: list[NormalizedPoint] = []
    for row in rows or []:
        cal = _parse_calendar_date(row.get("calendarDate"))
        if cal is None:
            continue
        t = _midday_utc(cal)
        _emit(
            points,
            K.STEPS,
            value=_num(row.get("totalSteps")),
            effective_time=t,
            effective_date=cal,
            source=source,
        )
    return points


def map_training_readiness(
    payload: Mapping[str, Any] | list[Any], *, source: str
) -> list[NormalizedPoint]:
    """Map ``get_training_readiness`` (a LIST) -> readiness score.

    Takes the ``AFTER_WAKEUP_RESET`` entry when present, else the first entry.
    """
    points: list[NormalizedPoint] = []
    entries = payload if isinstance(payload, list) else [payload]
    chosen: Mapping[str, Any] | None = None
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if (
            entry.get("feedbackShort") == "AFTER_WAKEUP_RESET"
            or entry.get("timestampType") == "AFTER_WAKEUP_RESET"
        ):
            chosen = entry
            break
        if chosen is None:
            chosen = entry
    if chosen is None:
        return points
    cal = _parse_calendar_date(chosen.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)
    _emit(
        points,
        K.TRAINING_READINESS,
        value=_num(chosen.get("score")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    return points


def map_max_metrics(
    payload: Mapping[str, Any] | list[Any], *, source: str
) -> list[NormalizedPoint]:
    """Map ``get_max_metrics`` -> VO2max (running) + fitness age."""
    points: list[NormalizedPoint] = []
    entry = payload[0] if isinstance(payload, list) and payload else payload
    if not isinstance(entry, Mapping):
        return points
    generic = entry.get("generic") or {}
    cal = _parse_calendar_date(entry.get("calendarDate") or generic.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)
    vo2 = _num(generic.get("vo2MaxPreciseValue")) or _num(generic.get("vo2MaxValue"))
    _emit(points, K.VO2MAX, value=vo2, effective_time=t, effective_date=cal, source=source)
    _emit(
        points,
        K.FITNESS_AGE,
        value=_num(generic.get("fitnessAge")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    return points


def map_body_composition(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_body_composition`` daily row (grams -> kg at this boundary).

    Garmin reports weight / muscle mass in GRAMS; we divide by 1000 to hand a
    canonical kg value to ``normalize_metric`` (the weight matrix row is already
    canonical-kg, no further conversion). Body fat is a percentage; BMI kg/m2.
    """
    points: list[NormalizedPoint] = []
    cal = _parse_calendar_date(payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)

    weight_g = _num(payload.get("weight"))
    if weight_g is not None:
        _emit(
            points,
            K.BODY_WEIGHT,
            value=weight_g / _GRAMS_PER_KG,
            effective_time=t,
            effective_date=cal,
            source=source,
        )
    muscle_g = _num(payload.get("muscleMass"))
    if muscle_g is not None:
        _emit(
            points,
            K.MUSCLE_MASS,
            value=muscle_g / _GRAMS_PER_KG,
            effective_time=t,
            effective_date=cal,
            source=source,
        )
    _emit(
        points,
        K.BMI,
        value=_num(payload.get("bmi")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    _emit(
        points,
        K.BODY_FAT,
        value=_num(payload.get("bodyFat")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    return points


# Dispatch table: logical payload name -> mapper. Used by sync/gdpr callers so a
# single place decides which shape a mapper consumes.
MATRIX: dict[str, Any] = {
    "user_summary": map_user_summary,
    "stress": map_stress,
    "hrv": map_hrv,
    "spo2": map_spo2,
    "sleep": map_sleep,
    "body_battery": map_body_battery,
    "daily_steps": map_daily_steps,
    "training_readiness": map_training_readiness,
    "max_metrics": map_max_metrics,
    "body_composition": map_body_composition,
}
