"""Unit tests for the shared normalizer + UCUM units + interpretation."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.fhir import codesystems as CS
from garmindash.normalize.interpretation import interpret, to_fhir_interpretation
from garmindash.normalize.normalizer import normalize_metric
from garmindash.normalize.units import convert, is_convertible

_T = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
_D = date(2026, 7, 1)


def test_normalize_heart_rate() -> None:
    p = normalize_metric(
        "garmin.heart_rate",
        value=62,
        effective_time=_T,
        effective_date=_D,
        source="connect_api",
    )
    assert p.loinc_code == "8867-4"
    assert p.code_system == CS.LOINC
    assert p.unit == "/min"
    assert p.is_official is True
    assert p.category == "vital-signs"
    assert p.value_num == 62.0


def test_normalize_steps_daily() -> None:
    p = normalize_metric(
        "garmin.steps",
        value=8421,
        effective_time=_T,
        effective_date=_D,
        source="gdpr_export",
    )
    assert p.loinc_code == "41950-7"
    assert p.unit == "/d"
    assert p.is_official is True
    assert p.category == "activity"


def test_normalize_body_battery_is_local() -> None:
    p = normalize_metric(
        "garmin.body_battery",
        value=77,
        effective_time=_T,
        effective_date=_D,
        source="connect_api",
    )
    assert p.code_system == CS.GARMIN_METRICS
    assert p.loinc_code == "GD-BODYBATTERY"
    assert p.unit == "{score}"
    assert p.is_official is False
    assert p.category == "survey"


def test_normalize_hba1c_lab() -> None:
    p = normalize_metric(
        "lab.hba1c",
        value=5.4,
        effective_time=_T,
        effective_date=_D,
        source="lab_pdf",
    )
    assert p.loinc_code == "4548-4"
    assert p.code_system == CS.LOINC
    assert p.unit == "%"
    assert p.is_official is True
    assert p.category == "laboratory"


def test_glucose_native_unit_conversion_applied() -> None:
    # Matrix native_unit is None for glucose (canonical mg/dL), so value passes
    # through unchanged; the conversion metadata targets mmol/L for downstream.
    p = normalize_metric(
        "lab.glucose",
        value=90,
        effective_time=_T,
        effective_date=_D,
        source="lab_pdf",
    )
    assert p.unit == "mg/dL"
    assert p.value_num == 90.0


def test_unknown_metric_key_raises_loudly() -> None:
    with pytest.raises(KeyError, match="unknown metric_key"):
        normalize_metric(
            "garmin.definitely_not_a_metric",
            value=1,
            effective_time=_T,
            effective_date=_D,
            source="connect_api",
        )


def test_invalid_source_raises() -> None:
    with pytest.raises(ValueError, match="invalid source"):
        normalize_metric(
            "garmin.heart_rate",
            value=60,
            effective_time=_T,
            effective_date=_D,
            source="not_a_source",
        )


def test_value_text_passthrough_for_categorical() -> None:
    p = normalize_metric(
        "garmin.training_status",
        value_text="productive",
        effective_time=_T,
        effective_date=_D,
        source="connect_api",
    )
    assert p.value_text == "productive"
    assert p.value_num is None
    assert p.unit is None


# --- units --------------------------------------------------------------


def test_is_convertible_glucose() -> None:
    assert is_convertible(metric_key="lab.glucose", from_unit="mg/dL", to_unit="mmol/L")
    assert is_convertible(from_unit="mg/dL", to_unit="mmol/L")


def test_convert_glucose_explicit() -> None:
    # 90 mg/dL -> ~4.995 mmol/L
    out = convert(90, metric_key="lab.glucose", from_unit="mg/dL", to_unit="mmol/L")
    assert out == pytest.approx(90 * 0.0555, rel=1e-9)


def test_convert_identity() -> None:
    assert convert(5.0, from_unit="%", to_unit="%") == 5.0


def test_convert_unknown_raises() -> None:
    with pytest.raises(ValueError, match="no gated conversion"):
        convert(1.0, from_unit="furlongs", to_unit="fortnights")


@given(st.floats(min_value=1.0, max_value=1000.0, allow_nan=False, allow_infinity=False))
def test_glucose_roundtrip(mgdl: float) -> None:
    mmol = convert(mgdl, metric_key="lab.glucose", from_unit="mg/dL", to_unit="mmol/L")
    back = convert(mmol, metric_key="lab.glucose", from_unit="mmol/L", to_unit="mg/dL")
    assert back == pytest.approx(mgdl, rel=1e-9)


@given(st.floats(min_value=0.5, max_value=20.0, allow_nan=False, allow_infinity=False))
def test_creatinine_roundtrip(mgdl: float) -> None:
    umol = convert(
        mgdl, metric_key="lab.creatinine", from_unit="mg/dL", to_unit="umol/L"
    )
    back = convert(
        umol, metric_key="lab.creatinine", from_unit="umol/L", to_unit="mg/dL"
    )
    assert back == pytest.approx(mgdl, rel=1e-9)


# --- interpretation -----------------------------------------------------


def test_interpret_flags() -> None:
    assert interpret(5.0, 3.0, 7.0) == "N"
    assert interpret(2.0, 3.0, 7.0) == "L"
    assert interpret(9.0, 3.0, 7.0) == "H"
    assert interpret(3.0, 3.0, 7.0) == "N"  # on bound
    assert interpret(None, 3.0, 7.0) is None
    assert interpret(5.0, None, None) is None


def test_interpret_one_sided() -> None:
    assert interpret(120.0, None, 100.0) == "H"
    assert interpret(80.0, None, 100.0) == "N"


def test_to_fhir_interpretation() -> None:
    cc = to_fhir_interpretation("H")
    assert cc is not None
    coding = cc["coding"][0]
    assert coding["system"] == CS.INTERPRETATION
    assert coding["code"] == "H"
    assert coding["display"] == "High"
    assert to_fhir_interpretation(None) is None
