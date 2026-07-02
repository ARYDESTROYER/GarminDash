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
    points = mappers.map_training_readiness(_load("training_readiness.json"), source="connect_api")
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


def test_map_max_metrics_cycling_block() -> None:
    points = mappers.map_max_metrics(_load("max_metrics.json"), source="connect_api")
    by = _by_key(points)
    cyc = by["garmin.vo2max_cycling"]
    assert cyc.loinc_code == "GD-VO2MAX-CYCLING"  # never collides with running 60842-2
    assert cyc.code_system == CS.GARMIN_METRICS
    assert cyc.value_num == 52.1


def test_map_max_metrics_null_cycling_skipped() -> None:
    payload = [{"generic": {"calendarDate": "2026-07-01", "vo2MaxValue": 48.0}, "cycling": None}]
    by = _by_key(mappers.map_max_metrics(payload, source="connect_api"))
    assert "garmin.vo2max_cycling" not in by
    assert by["garmin.vo2max"].value_num == 48.0


# --------------------------------------------------------------------------- body composition
def test_map_body_composition_grams_to_kg() -> None:
    points = mappers.map_body_composition(_load("biometrics.json")[0], source="gdpr_export")
    by = _by_key(points)
    assert by["garmin.body_weight"].value_num == 74.6  # 74600 g -> kg
    assert by["garmin.body_weight"].unit == "kg"
    assert by["garmin.muscle_mass"].value_num == 32.4
    assert by["garmin.bmi"].value_num == 22.9
    assert by["garmin.body_fat_percent"].value_num == 17.4


def test_map_body_composition_height_cm() -> None:
    by = _by_key(mappers.map_body_composition(_load("biometrics.json")[0], source="gdpr_export"))
    height = by["garmin.height"]
    assert height.loinc_code == "8302-2"
    assert height.unit == "cm"
    assert height.value_num == 178.0


def test_map_body_composition_date_weight_list_shape() -> None:
    payload = {
        "startDate": "2026-07-01",
        "endDate": "2026-07-01",
        "dateWeightList": [{"calendarDate": "2026-07-01", "weight": 74600, "bmi": 22.9}],
        "totalAverage": {"weight": 74600},
    }
    by = _by_key(mappers.map_body_composition(payload, source="connect_api"))
    assert by["garmin.body_weight"].value_num == 74.6
    assert by["garmin.bmi"].value_num == 22.9


# --------------------------------------------------------------------------- heart rates
def test_map_heart_rates_daily_avg_max_and_rhr() -> None:
    points = mappers.map_heart_rates(_load("heart_rates.json"), source="connect_api")
    by = _by_key(points)
    hr = by["garmin.heart_rate"]
    assert hr.loinc_code == "8867-4"
    assert hr.unit == "/min"
    assert hr.value_num == 65.0  # mean of 60, 70; null sample dropped
    assert by["garmin.max_heart_rate"].loinc_code == "GD-MAXHR"
    assert by["garmin.max_heart_rate"].value_num == 168.0
    assert by["garmin.resting_heart_rate"].value_num == 51.0


def test_map_heart_rates_all_null_samples_emit_no_avg() -> None:
    payload = {"calendarDate": "2026-07-01", "heartRateValues": [[1, None], [2, None]]}
    by = _by_key(mappers.map_heart_rates(payload, source="connect_api"))
    assert "garmin.heart_rate" not in by


def test_map_user_summary_emits_max_heart_rate() -> None:
    by = _by_key(mappers.map_user_summary(_load("user_summary.json"), source="connect_api"))
    assert by["garmin.max_heart_rate"].value_num == 168.0


# --------------------------------------------------------------------------- respiration
def test_map_respiration_prefers_waking_avg() -> None:
    points = mappers.map_respiration(_load("respiration.json"), source="connect_api")
    resp = _by_key(points)["garmin.respiration_rate"]
    assert resp.loinc_code == "9279-1"
    assert resp.unit == "/min"
    assert resp.value_num == 14.0


def test_map_respiration_negative_sentinel_dropped() -> None:
    payload = {
        "calendarDate": "2026-07-01",
        "avgWakingRespirationValue": -1.0,
        "avgSleepRespirationValue": -2.0,
    }
    assert mappers.map_respiration(payload, source="connect_api") == []


def test_map_respiration_falls_back_to_sleep_avg() -> None:
    payload = {"calendarDate": "2026-07-01", "avgSleepRespirationValue": 13.0}
    by = _by_key(mappers.map_respiration(payload, source="connect_api"))
    assert by["garmin.respiration_rate"].value_num == 13.0


# --------------------------------------------------------------------------- hydration
def test_map_hydration_logged_intake() -> None:
    points = mappers.map_hydration(_load("hydration.json"), source="connect_api")
    hyd = _by_key(points)["garmin.hydration_intake"]
    assert hyd.loinc_code == "GD-HYDRATION"
    assert hyd.value_num == 1650.0  # mL == g for water, documented on the row
    assert hyd.unit == "g"


def test_map_hydration_nothing_logged_emits_nothing() -> None:
    payload = {"calendarDate": "2026-07-01", "valueInML": None, "goalInML": 2400.0}
    assert mappers.map_hydration(payload, source="connect_api") == []


# --------------------------------------------------------------------------- menstrual
def test_map_menstrual_cycle_day_and_phase() -> None:
    points = mappers.map_menstrual(_load("menstrual.json"), source="connect_api")
    by = _by_key(points)
    assert by["garmin.menstrual_cycle_day"].value_num == 14.0
    phase = by["garmin.menstrual_phase"]
    assert phase.value_text == "ovulation"
    assert phase.value_num is None
    assert phase.unit is None


def test_map_menstrual_none_skipped() -> None:
    assert mappers.map_menstrual(None, source="connect_api") == []
    assert mappers.map_menstrual({}, source="connect_api") == []


# --------------------------------------------------------------------------- training status
def test_map_training_status_nested_device_shape() -> None:
    points = mappers.map_training_status(_load("training_status.json"), source="connect_api")
    by = _by_key(points)
    status = by["garmin.training_status"]
    assert status.value_text == "productive"  # PRODUCTIVE_4 -> canonical token
    assert status.value_num is None
    load = by["garmin.training_load"]
    assert load.loinc_code == "GD-TRAINING-LOAD"
    assert load.value_num == 352.0


def test_map_training_status_flat_shape() -> None:
    payload = {
        "calendarDate": "2026-07-01",
        "trainingStatusFeedbackPhrase": "RECOVERY_2",
        "dailyTrainingLoadAcute": 120,
    }
    by = _by_key(mappers.map_training_status(payload, source="connect_api"))
    assert by["garmin.training_status"].value_text == "recovery"
    assert by["garmin.training_load"].value_num == 120.0


# --------------------------------------------------------------------------- activities
def test_map_activities_daily_max_training_effect() -> None:
    points = mappers.map_activities(_load("activities.json"), source="connect_api")
    by_day = {(p.effective_date, p.metric_key): p for p in points}
    d1 = date(2026, 7, 1)
    assert by_day[(d1, "garmin.training_effect_aerobic")].value_num == 3.2  # max of 3.2, 2.1
    assert by_day[(d1, "garmin.training_effect_anaerobic")].value_num == 1.4  # max of 0.8, 1.4
    d0 = date(2026, 6, 30)
    assert by_day[(d0, "garmin.training_effect_aerobic")].value_num == 1.1


def test_map_activities_empty_list() -> None:
    assert mappers.map_activities([], source="connect_api") == []
    assert mappers.map_activities(None, source="connect_api") == []


# --------------------------------------------------------------------------- endurance / hill
def test_map_endurance_score() -> None:
    points = mappers.map_endurance_score(_load("endurance_score.json"), source="connect_api")
    score = _by_key(points)["garmin.endurance_score"]
    assert score.loinc_code == "GD-ENDURANCE-SCORE"
    assert score.value_num == 6238.0


def test_map_hill_score_flat_and_dto_list() -> None:
    points = mappers.map_hill_score(_load("hill_score.json"), source="connect_api")
    assert _by_key(points)["garmin.hill_score"].value_num == 68.0

    wrapped = {
        "hillScoreDTOList": [
            {"calendarDate": "2026-06-30", "overallScore": 66},
            {"calendarDate": "2026-07-01", "overallScore": 68},
        ]
    }
    points = mappers.map_hill_score(wrapped, source="connect_api")
    assert {p.effective_date for p in points} == {date(2026, 6, 30), date(2026, 7, 1)}


# --------------------------------------------------------------------------- sleep efficiency
def test_map_sleep_emits_efficiency_from_gmt_window() -> None:
    by = _by_key(mappers.map_sleep(_load("sleep.json"), source="connect_api"))
    eff = by["garmin.sleep_efficiency"]
    assert eff.loinc_code == "sleep-efficiency"
    assert eff.unit == "%"
    # fixture window: 27000 s in bed, 27000 s asleep -> 100.0
    assert eff.value_num == 100.0


def test_map_sleep_efficiency_falls_back_to_stage_sum() -> None:
    payload = {
        "dailySleepDTO": {
            "calendarDate": "2026-07-01",
            "sleepTimeSeconds": 27000,
            "awakeSleepSeconds": 3000,
        }
    }
    by = _by_key(mappers.map_sleep(payload, source="connect_api"))
    assert by["garmin.sleep_efficiency"].value_num == 90.0  # 27000/30000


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
    assert (
        mappers.map_sleep({"dailySleepDTO": {"calendarDate": "nonsense"}}, source="connect_api")
        == []
    )
    assert mappers.map_spo2({"calendarDate": None, "averageSpO2": 95}, source="connect_api") == []


# --------------------------------------------------------- producer coverage (THE gate)
# Representative fixture per logical endpoint; running every mapper over these
# must produce every garmin.* matrix key that is not explicitly MANUAL_ONLY.
_ENDPOINT_FIXTURES: dict[str, str] = {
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
    "body_composition": "biometrics.json",
    "daily_steps": "steps.json",
    "endurance_score": "endurance_score.json",
    "hill_score": "hill_score.json",
    "activities_by_date": "activities.json",
}


def _produced_keys() -> set[str]:
    produced: set[str] = set()
    for logical, fixture in _ENDPOINT_FIXTURES.items():
        payload = _load(fixture)
        if logical == "body_composition":  # biometrics fixture is a record list
            for record in payload:
                points = mappers.MATRIX[logical](record, source="gdpr_export")
                produced |= {p.metric_key for p in points}
            continue
        produced |= {p.metric_key for p in mappers.MATRIX[logical](payload, source="connect_api")}
    return produced


def test_every_endpoint_fixture_is_covered() -> None:
    """Every mapper dispatch key has a representative fixture in this suite."""
    assert set(_ENDPOINT_FIXTURES) == set(mappers.MATRIX)


def test_every_garmin_matrix_key_has_a_producer_or_is_manual_only() -> None:
    """THE mapper-coverage gate: no garmin.* matrix key may be unproducible.

    Every ``garmin.*`` key in the coverage matrix must be either emitted by a
    mapper run over a representative fixture, or listed in the explicit
    ``mappers.MANUAL_ONLY`` set (producible via POST /api/metrics/manual).
    A key in both, or in neither, fails loudly.
    """
    from garmindash.coverage.matrix import MATRIX as COVERAGE

    garmin_keys = {k for k in COVERAGE if k.startswith("garmin.")}
    produced = _produced_keys()

    unproducible = garmin_keys - produced - mappers.MANUAL_ONLY
    assert not unproducible, (
        f"garmin.* keys with no producer and not MANUAL_ONLY: {sorted(unproducible)}"
    )

    overlap = produced & mappers.MANUAL_ONLY
    assert not overlap, f"MANUAL_ONLY keys that DO have a mapper producer: {sorted(overlap)}"

    stray = mappers.MANUAL_ONLY - garmin_keys
    assert not stray, f"MANUAL_ONLY entries not in the coverage matrix: {sorted(stray)}"

    # Producers may only emit keys the matrix knows (normalize_metric enforces
    # this at runtime too, but assert it here for a readable failure).
    assert produced <= set(COVERAGE)
