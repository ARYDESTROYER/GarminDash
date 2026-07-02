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

# Metric keys with NO automated Garmin producer: they enter the system only via
# ``POST /api/metrics/manual`` (source='manual', highest precedence). The
# mapper-coverage bijection test recognizes this set explicitly, so a key here
# is a deliberate, documented decision — never a silent gap.
#
#   blood_pressure_*    Garmin Index BPM is rare hardware; user-entered readings
#                       are the trusted source (get_blood_pressure left to a
#                       future adapter if the device is ever present).
#   body_temperature    no garminconnect 0.3.6 getter for core body temperature
#                       (verified against the installed library's surface).
#   skin_temperature    overnight skin temp has no garminconnect 0.3.6 getter
#                       (verified against the installed library's surface).
MANUAL_ONLY: frozenset[str] = frozenset(
    {
        K.BP_SYSTOLIC.value,
        K.BP_DIASTOLIC.value,
        K.BODY_TEMPERATURE.value,
        K.SKIN_TEMPERATURE.value,
    }
)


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
        K.MAX_HEART_RATE,
        value=_num(payload.get("maxHeartRate")),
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

    # Sleep efficiency = TST / time-in-bed (%). Time in bed comes from the GMT
    # sleep window when present, else total sleep + intra-sleep awake seconds.
    total_s = _num(dto.get("sleepTimeSeconds"))
    awake_s = _num(dto.get("awakeSleepSeconds")) or 0.0
    start_ms = _num(dto.get("sleepStartTimestampGMT"))
    end_ms = _num(dto.get("sleepEndTimestampGMT"))
    window_s: float | None = None
    if start_ms is not None and end_ms is not None and end_ms > start_ms:
        window_s = (end_ms - start_ms) / 1000.0
    elif total_s is not None and (total_s + awake_s) > 0:
        window_s = total_s + awake_s
    if total_s is not None and window_s is not None and window_s > 0:
        efficiency = min(100.0, round(100.0 * total_s / window_s, 1))
        _emit(
            points,
            K.SLEEP_EFFICIENCY,
            value=efficiency,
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
    """Map ``get_max_metrics`` -> VO2max (running + cycling) + fitness age.

    The ``cycling`` block (often ``null``) carries a separate cycling VO2max,
    coded under the local ``GD-VO2MAX-CYCLING`` row so it never collides with
    the running value on the same day.
    """
    points: list[NormalizedPoint] = []
    entry = payload[0] if isinstance(payload, list) and payload else payload
    if not isinstance(entry, Mapping):
        return points
    generic = entry.get("generic") or {}
    cycling = entry.get("cycling") or {}
    cal = _parse_calendar_date(
        entry.get("calendarDate") or generic.get("calendarDate") or cycling.get("calendarDate")
    )
    if cal is None:
        return points
    t = _midday_utc(cal)
    vo2 = _num(generic.get("vo2MaxPreciseValue")) or _num(generic.get("vo2MaxValue"))
    _emit(points, K.VO2MAX, value=vo2, effective_time=t, effective_date=cal, source=source)
    if isinstance(cycling, Mapping):
        vo2_cycling = _num(cycling.get("vo2MaxPreciseValue")) or _num(cycling.get("vo2MaxValue"))
        _emit(
            points,
            K.VO2MAX_CYCLING,
            value=vo2_cycling,
            effective_time=t,
            effective_date=cal,
            source=source,
        )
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
    """Map ``get_body_composition`` / GDPR biometrics rows (grams -> kg here).

    Garmin reports weight / muscle mass in GRAMS; we divide by 1000 to hand a
    canonical kg value to ``normalize_metric`` (the weight matrix row is already
    canonical-kg, no further conversion). Body fat is a percentage; BMI kg/m2;
    height (GDPR biometrics) is already centimetres. The connect-API range shape
    wraps per-day rows in ``dateWeightList`` — each row is recursed through this
    same mapper.
    """
    points: list[NormalizedPoint] = []
    rows = payload.get("dateWeightList")
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, Mapping):
                points.extend(map_body_composition(row, source=source))
        return points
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
    # GDPR biometrics carry height in centimetres (canonical, no conversion).
    _emit(
        points,
        K.HEIGHT,
        value=_num(payload.get("height")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    return points


def map_heart_rates(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_heart_rates`` -> daily average HR + device daily max HR + RHR.

    ``heartRateValues`` is ``[[epoch_ms, hr|null], ...]`` (~2-min samples). The
    daily-summary HEART_RATE Observation is the mean of the non-null samples
    (the intraday series itself belongs in the hypertable, not FHIR). Null-only
    sample arrays emit nothing.
    """
    points: list[NormalizedPoint] = []
    cal = _parse_calendar_date(payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)

    samples = payload.get("heartRateValues") or []
    values: list[float] = []
    for sample in samples:
        if isinstance(sample, (list, tuple)) and len(sample) >= 2:
            hr = _num(sample[1])
            if hr is not None:
                values.append(hr)
    if values:
        _emit(
            points,
            K.HEART_RATE,
            value=round(sum(values) / len(values), 1),
            effective_time=t,
            effective_date=cal,
            source=source,
        )
    _emit(
        points,
        K.MAX_HEART_RATE,
        value=_num(payload.get("maxHeartRate")),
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
    return points


def map_respiration(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_respiration_data`` -> daily average respiration rate (/min).

    Prefers the waking average, falling back to the sleep average. Negative
    values are Garmin no-data sentinels and are dropped, never stored.
    """
    points: list[NormalizedPoint] = []
    cal = _parse_calendar_date(payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)
    avg = _num(payload.get("avgWakingRespirationValue"))
    if avg is None or avg < 0:
        avg = _num(payload.get("avgSleepRespirationValue"))
    if avg is None or avg < 0:
        log.debug("garmin_respiration_sentinel_or_missing", calendar_date=str(cal), value=avg)
        return points
    _emit(
        points, K.RESPIRATION_RATE, value=avg, effective_time=t, effective_date=cal, source=source
    )
    return points


def map_hydration(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_hydration_data`` -> daily logged intake.

    ``valueInML`` is millilitres; the matrix row stores grams (1 mL water == 1 g,
    documented on the row's crosswalk note), so the number passes through as-is.
    ``None`` (nothing logged) emits nothing rather than a false 0.
    """
    points: list[NormalizedPoint] = []
    cal = _parse_calendar_date(payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)
    _emit(
        points,
        K.HYDRATION_INTAKE,
        value=_num(payload.get("valueInML")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    return points


def map_menstrual(payload: Mapping[str, Any] | None, *, source: str) -> list[NormalizedPoint]:
    """Map ``get_menstrual_data_for_date`` -> cycle day + categorical phase.

    ``None``/empty payload (tracking not enabled) emits nothing. The date key is
    ``calendarDate`` when present, else Garmin's ``deltaDate``.
    """
    points: list[NormalizedPoint] = []
    if not payload:
        return points
    cal = _parse_calendar_date(payload.get("calendarDate") or payload.get("deltaDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)
    _emit(
        points,
        K.MENSTRUAL_CYCLE_DAY,
        value=_num(payload.get("dayInCycle")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    phase = payload.get("phaseType") or payload.get("phase")
    if isinstance(phase, str) and phase.strip():
        _emit(
            points,
            K.MENSTRUAL_PHASE,
            value_text=phase.strip().lower(),
            effective_time=t,
            effective_date=cal,
            source=source,
        )
    return points


def _status_token(phrase: str) -> str:
    """``'PRODUCTIVE_4'`` -> ``'productive'`` (strip trailing variant digits)."""
    token = phrase.strip().lower()
    return token.rstrip("0123456789").rstrip("_")


def map_training_status(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_training_status`` -> categorical status + acute training load.

    The live payload nests per-device entries under
    ``mostRecentTrainingStatus.latestTrainingStatusData``; we take the entry with
    the newest ``calendarDate``. A flat ``{calendarDate, trainingStatus...}``
    record (GDPR / tests) is accepted directly.
    """
    points: list[NormalizedPoint] = []
    entry: Mapping[str, Any] = payload
    latest = (payload.get("mostRecentTrainingStatus") or {}).get("latestTrainingStatusData")
    if isinstance(latest, Mapping) and latest:
        candidates = [v for v in latest.values() if isinstance(v, Mapping)]
        if candidates:
            entry = max(candidates, key=lambda e: str(e.get("calendarDate") or ""))
    cal = _parse_calendar_date(entry.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)

    phrase = entry.get("trainingStatusFeedbackPhrase")
    if isinstance(phrase, str) and phrase.strip():
        _emit(
            points,
            K.TRAINING_STATUS,
            value_text=_status_token(phrase),
            effective_time=t,
            effective_date=cal,
            source=source,
        )
    acute = entry.get("acuteTrainingLoadDTO") or {}
    load = _num(acute.get("dailyTrainingLoadAcute")) if isinstance(acute, Mapping) else None
    if load is None:
        load = _num(entry.get("dailyTrainingLoadAcute"))
    if load is None:
        load = _num(entry.get("weeklyTrainingLoad"))
    _emit(points, K.TRAINING_LOAD, value=load, effective_time=t, effective_date=cal, source=source)
    return points


def map_activities(rows: Iterable[Mapping[str, Any]], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_activities_by_date`` -> daily max aerobic/anaerobic training effect.

    Training effect is a per-session peak (0.0-5.0); the daily rollup is the max
    across that local day's activities, bucketed by the ``startTimeLocal`` date.
    Canonical per-second activity data comes from the FIT download, never these
    JSON summaries (design: JSON enumerates, FIT is source of truth).
    """
    daily_aerobic: dict[date, float] = {}
    daily_anaerobic: dict[date, float] = {}
    for row in rows or []:
        if not isinstance(row, Mapping):
            continue
        start_local = row.get("startTimeLocal") or row.get("startTimeGMT") or ""
        cal = _parse_calendar_date(str(start_local)[:10] if start_local else None)
        if cal is None:
            continue
        aerobic = _num(row.get("aerobicTrainingEffect"))
        if aerobic is not None:
            daily_aerobic[cal] = max(daily_aerobic.get(cal, 0.0), aerobic)
        anaerobic = _num(row.get("anaerobicTrainingEffect"))
        if anaerobic is not None:
            daily_anaerobic[cal] = max(daily_anaerobic.get(cal, 0.0), anaerobic)

    points: list[NormalizedPoint] = []
    for cal in sorted(set(daily_aerobic) | set(daily_anaerobic)):
        t = _midday_utc(cal)
        _emit(
            points,
            K.TRAINING_EFFECT_AEROBIC,
            value=daily_aerobic.get(cal),
            effective_time=t,
            effective_date=cal,
            source=source,
        )
        _emit(
            points,
            K.TRAINING_EFFECT_ANAEROBIC,
            value=daily_anaerobic.get(cal),
            effective_time=t,
            effective_date=cal,
            source=source,
        )
    return points


def _map_overall_score(
    payload: Mapping[str, Any], key: K, *, source: str, list_key: str
) -> list[NormalizedPoint]:
    """Shared shape for endurance/hill score: flat ``overallScore`` or a DTO list."""
    points: list[NormalizedPoint] = []
    rows = payload.get(list_key)
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, Mapping):
                points.extend(_map_overall_score(row, key, source=source, list_key=list_key))
        return points
    cal = _parse_calendar_date(payload.get("calendarDate"))
    if cal is None:
        return points
    t = _midday_utc(cal)
    _emit(
        points,
        key,
        value=_num(payload.get("overallScore")),
        effective_time=t,
        effective_date=cal,
        source=source,
    )
    return points


def map_endurance_score(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_endurance_score`` -> daily overall endurance score."""
    return _map_overall_score(
        payload, K.ENDURANCE_SCORE, source=source, list_key="enduranceScoreDTOList"
    )


def map_hill_score(payload: Mapping[str, Any], *, source: str) -> list[NormalizedPoint]:
    """Map ``get_hill_score`` -> daily overall hill score."""
    return _map_overall_score(payload, K.HILL_SCORE, source=source, list_key="hillScoreDTOList")


# Dispatch table: logical payload name -> mapper. Used by sync/gdpr callers so a
# single place decides which shape a mapper consumes. Keys mirror
# ``endpoints.METHOD_MAP`` (minus the non-metric FIT download endpoints) — the
# bijection test enforces this 1:1.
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
    "heart_rates": map_heart_rates,
    "respiration": map_respiration,
    "hydration": map_hydration,
    "menstrual": map_menstrual,
    "training_status": map_training_status,
    "activities_by_date": map_activities,
    "endurance_score": map_endurance_score,
    "hill_score": map_hill_score,
}
