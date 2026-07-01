"""Unit tests for the pure Garmin-JSON -> NormalizedPoint mappers.

These assert each fixture maps to the correct LOINC/local codes + UCUM units via
the coverage matrix, that sentinels are dropped, and that daily bucketing uses
``calendarDate``. NO garminconnect / garmin-fit-sdk import happens at collection.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from garmindash.fhir import codesystems as CS
from garmindash.ingest.garmin import mappers

_FIX = Path(__file__).resolve().parents[1] / "fixtures" / "garmin"


def _load(name: str) -> object:
    return json.loads((_FIX / name).read_text())


def _by_key(points: list) -> dict[str, object]:
    return {p.metric_key: p for p in points}


# --------------------------------------------------------------------------- sleep
def test_map_sleep_codes_units_and_bucket() -> None:
    points = mappers.map_sleep(_load("sleep.json"), source="connect_api")
    by = _by_key(points)

    total = by["garmin.sleep_total"]
    assert total.loinc_code == "93832-4"
    assert total.code_system == CS.LOINC
    assert total.unit == "s"
    assert total.value_num == 27000.0
    assert total.is_official is True
    assert total.effective_date == date(2026, 7, 1)  # wake date bucket

    assert by["garmin.sleep_deep"].loinc_code == "93831-6"
    assert by["garmin.sleep_light"].loinc_code == "93830-8"
    assert by["garmin.sleep_rem"].loinc_code == "93829-0"
    assert by["garmin.sleep_awake"].value_num == 900.0

    score = by["garmin.sleep_score"]
    assert score.code_system == CS.GARMIN_METRICS
    assert score.loinc_code == "GD-SLEEPSCORE"
    assert score.value_num == 82.0
    assert score.is_official is False


def test_map_sleep_empty_payload_yields_nothing() -> None:
    assert mappers.map_sleep({}, source="connect_api") == []
    assert mappers.map_sleep({"dailySleepDTO": {}}, source="connect_api") == []


# --------------------------------------------------------------------------- hrv
def test_map_hrv_rmssd_and_status() -> None:
    points = mappers.map_hrv(_load("hrv.json"), source="connect_api")
    by = _by_key(points)

    rmssd = by["garmin.hrv_rmssd"]
    assert rmssd.code_system == CS.HRV
    assert rmssd.loinc_code == "rmssd"  # NOT LOINC 80404-7 (SDNN)
    assert rmssd.unit == "ms"
    assert rmssd.value_num == 52.0

    status = by["garmin.hrv_status"]
    assert status.value_text == "balanced"
    assert status.value_num is None
    assert status.unit is None


def test_map_hrv_none_skipped() -> None:
    assert mappers.map_hrv(None, source="connect_api") == []
    assert mappers.map_hrv({}, source="connect_api") == []


# --------------------------------------------------------------------------- stress
def test_map_stress_daily_avg() -> None:
    points = mappers.map_stress(_load("stress.json"), source="connect_api")
    by = _by_key(points)
    stress = by["garmin.stress"]
    assert stress.loinc_code == "GD-STRESS"
    assert stress.code_system == CS.GARMIN_METRICS
    assert stress.unit == "{score}"
    assert stress.value_num == 34.0
    assert stress.effective_date == date(2026, 7, 1)


def test_map_stress_sentinel_dropped() -> None:
    points = mappers.map_stress(_load("stress_sentinel.json"), source="connect_api")
    assert points == []  # avg == -1 -> dropped, never stored as 0


def test_map_stress_sentinel_values_dropped_individually() -> None:
    for sentinel in (-1, -2):
        payload = {"calendarDate": "2026-07-01", "avgStressLevel": sentinel}
        assert mappers.map_stress(payload, source="connect_api") == []


# --------------------------------------------------------------------------- spo2
def test_map_spo2() -> None:
    points = mappers.map_spo2(_load("spo2.json"), source="connect_api")
    spo2 = _by_key(points)["garmin.spo2"]
    assert spo2.loinc_code == "59408-5"
    assert spo2.unit == "%"
    assert spo2.value_num == 96.0


def test_map_spo2_null_skipped() -> None:
    payload = {"calendarDate": "2026-07-01", "averageSpO2": None}
    assert mappers.map_spo2(payload, source="connect_api") == []


# --------------------------------------------------------------------------- steps
def test_map_daily_steps_one_per_day() -> None:
    points = mappers.map_daily_steps(_load("steps.json"), source="gdpr_export")
    by_date = {p.effective_date: p for p in points}
    assert set(by_date) == {date(2026, 6, 30), date(2026, 7, 1)}
    p = by_date[date(2026, 7, 1)]
    assert p.loinc_code == "41950-7"
    assert p.unit == "/d"
    assert p.value_num == 12045.0
    assert p.source == "gdpr_export"


# --------------------------------------------------------------------------- body battery
def test_map_body_battery_daily_last_level() -> None:
    points = mappers.map_body_battery(_load("body_battery.json"), source="connect_api")
    by_date = {p.effective_date: p for p in points}
    # day 1 uses explicit bodyBatteryMostRecentValue
    assert by_date[date(2026, 6, 30)].value_num == 41.0
    # day 2 falls back to last sample level
    assert by_date[date(2026, 7, 1)].value_num == 66.0
    p = by_date[date(2026, 7, 1)]
    assert p.loinc_code == "GD-BODYBATTERY"
    assert p.unit == "{score}"


# --------------------------------------------------------------------------- user summary
def test_map_user_summary_rollup() -> None:
    points = mappers.map_user_summary(_load("user_summary.json"), source="connect_api")
    by = _by_key(points)
    assert by["garmin.steps"].value_num == 12045.0
    assert by["garmin.floors_climbed"].value_num == 14.0
    assert by["garmin.calories_active"].value_num == 720.0
    assert by["garmin.calories_total"].value_num == 2480.0
    assert by["garmin.distance"].value_num == 9102.0
    assert by["garmin.intensity_minutes_moderate"].value_num == 35.0
    assert by["garmin.intensity_minutes_vigorous"].value_num == 20.0
    assert by["garmin.resting_heart_rate"].value_num == 51.0
    assert by["garmin.resting_heart_rate"].loinc_code == "40443-4"
    assert by["garmin.body_battery"].value_num == 66.0
    assert by["garmin.stress"].value_num == 34.0


def test_map_user_summary_drops_stress_sentinel() -> None:
    payload = {"calendarDate": "2026-07-01", "averageStressLevel": -2, "totalSteps": 10}
    by = _by_key(mappers.map_user_summary(payload, source="connect_api"))
    assert "garmin.stress" not in by
    assert by["garmin.steps"].value_num == 10.0


# --------------------------------------------------------------------------- training readiness
def test_map_training_readiness_prefers_after_wakeup_reset() -> None:
    points = mappers.map_training_readiness(
        _load("training_readiness.json"), source="connect_api"
    )
    tr = _by_key(points)["garmin.training_readiness"]
    assert tr.value_num == 68.0  # AFTER_WAKEUP_RESET entry, not the 74 regular
    assert tr.loinc_code == "GD-TRAINING-READINESS"
    assert tr.unit == "{score}"


def test_map_training_readiness_falls_back_to_first() -> None:
    payload = [{"calendarDate": "2026-07-01", "score": 55, "timestampType": "REGULAR"}]
    tr = _by_key(mappers.map_training_readiness(payload, source="connect_api"))
    assert tr["garmin.training_readiness"].value_num == 55.0


# --------------------------------------------------------------------------- max metrics
def test_map_max_metrics_vo2_and_fitness_age() -> None:
    points = mappers.map_max_metrics(_load("max_metrics.json"), source="connect_api")
    by = _by_key(points)
    vo2 = by["garmin.vo2max"]
    assert vo2.loinc_code == "60842-2"
    assert vo2.code_system == CS.LOINC
    assert vo2.unit == "mL/(kg.min)"
    assert vo2.value_num == 48.3
    assert by["garmin.fitness_age"].value_num == 32.0


# --------------------------------------------------------------------------- body composition
def test_map_body_composition_grams_to_kg() -> None:
    points = mappers.map_body_composition(_load("biometrics.json")[0], source="gdpr_export")
    by = _by_key(points)
    assert by["garmin.body_weight"].value_num == 74.6  # 74600 g -> kg
    assert by["garmin.body_weight"].unit == "kg"
    assert by["garmin.muscle_mass"].value_num == 32.4
    assert by["garmin.bmi"].value_num == 22.9
    assert by["garmin.body_fat_percent"].value_num == 17.4


# --------------------------------------------------------------------------- invariants
def test_all_emitted_points_carry_effective_date_and_source() -> None:
    payloads = [
        (mappers.map_sleep, _load("sleep.json")),
        (mappers.map_user_summary, _load("user_summary.json")),
        (mappers.map_max_metrics, _load("max_metrics.json")),
    ]
    for fn, payload in payloads:
        for p in fn(payload, source="connect_api"):
            assert isinstance(p.effective_date, date)
            assert p.source == "connect_api"
            assert p.code_system in CS.ALL_SYSTEMS


def test_bad_calendar_date_skips_cleanly() -> None:
    assert mappers.map_sleep({"dailySleepDTO": {"calendarDate": "nonsense"}},
                             source="connect_api") == []
    assert mappers.map_spo2({"calendarDate": None, "averageSpO2": 95},
                            source="connect_api") == []
