"""THE acceptance gate for "all health data is supported per the standard".

Enumerates every metric the ingesters can emit (the static ``MetricKey`` enum)
and asserts each has exactly one ``metric_definitions`` row with a valid
LOINC-or-local code and a valid UCUM unit. "Coverage matrix green" == this file
passes. Any new emittable metric without a well-formed, standard-coded row fails
CI loudly (schema drift surfaces as a failing metric, never as lost data).
"""

from __future__ import annotations

import re

import pytest

from garmindash.coverage.matrix import (
    CODEABLE,
    MATRIX,
    QUANTITY,
    SAMPLED,
)
from garmindash.coverage.metric_key import MetricKey
from garmindash.fhir import codesystems as CS
from garmindash.fhir.ucum import VALID_UCUM, is_valid_ucum, ucum_display

LOINC_CODE_RE = re.compile(r"^\d{1,7}-\d$")  # LOINC: digits + '-' + Mod-10 check digit
VALUE_TYPES = {QUANTITY, SAMPLED, CODEABLE}
CATEGORIES = {"vital-signs", "activity", "laboratory", "survey"}

ALL_KEYS = list(MetricKey)
IDS = [k.value for k in ALL_KEYS]


def test_matrix_is_a_bijection_with_metric_key() -> None:
    """Every MetricKey has a row; every row maps to a known MetricKey."""
    enum_keys = {k.value for k in MetricKey}
    matrix_keys = set(MATRIX.keys())
    missing = enum_keys - matrix_keys
    extra = matrix_keys - enum_keys
    assert not missing, f"MetricKeys with no coverage-matrix row: {sorted(missing)}"
    assert not extra, f"Coverage-matrix rows with no MetricKey: {sorted(extra)}"


def test_matrix_is_reasonably_comprehensive() -> None:
    """Guard against accidental shrinkage of coverage."""
    assert len(MATRIX) >= 70, f"coverage matrix unexpectedly small: {len(MATRIX)}"
    # Both domains must be represented.
    assert any(k.startswith("garmin.") for k in MATRIX)
    assert any(k.startswith("lab.") for k in MATRIX)
    assert any(k.startswith("derived.") for k in MATRIX)


@pytest.mark.parametrize("key", ALL_KEYS, ids=IDS)
def test_every_metric_has_a_valid_standard_mapping(key: MetricKey) -> None:
    d = MATRIX[key.value]

    # --- code system + code well-formed ---
    assert d.code_system in CS.ALL_SYSTEMS, f"{key}: unknown code system {d.code_system}"
    assert d.code, f"{key}: empty code"
    assert d.display, f"{key}: empty display"
    assert d.loinc_version == CS.LOINC_VERSION

    if CS.is_loinc(d.code_system):
        assert d.is_official is True, f"{key}: LOINC code but is_official=False"
        assert LOINC_CODE_RE.match(d.code), f"{key}: malformed LOINC code {d.code!r}"
    else:
        assert CS.is_local(d.code_system), f"{key}: non-LOINC system must be local"
        assert d.is_official is False, f"{key}: local code but is_official=True"
        assert d.crosswalk_note, f"{key}: local code must carry a crosswalk note"

    # --- value type + category ---
    assert d.fhir_value_type in VALUE_TYPES, f"{key}: bad value type {d.fhir_value_type}"
    assert d.category in CATEGORIES, f"{key}: bad category {d.category}"

    # --- units: quantitative => valid UCUM; categorical => no unit ---
    if d.fhir_value_type in {QUANTITY, SAMPLED}:
        assert d.ucum_code is not None, f"{key}: quantitative metric missing UCUM"
        assert is_valid_ucum(d.ucum_code), f"{key}: invalid UCUM {d.ucum_code!r}"
        assert d.ucum_display == ucum_display(d.ucum_code), f"{key}: UCUM display mismatch"
    else:  # CodeableConcept
        assert d.ucum_code is None, f"{key}: categorical metric must not carry a unit"


def test_all_labs_are_official_loinc_laboratory() -> None:
    """Every blood-lab analyte must be a real LOINC laboratory observation."""
    for key, d in MATRIX.items():
        if not key.startswith("lab."):
            continue
        assert d.code_system == CS.LOINC, f"{key}: labs must use LOINC"
        assert d.is_official is True
        assert d.category == "laboratory"
        assert LOINC_CODE_RE.match(d.code)


def test_no_garmin_score_uses_percent_unit() -> None:
    """Proprietary 0-100 scores must be {score}/1, never % (design rule §1.5)."""
    for key in (
        "garmin.stress",
        "garmin.body_battery",
        "garmin.training_readiness",
        "garmin.sleep_score",
    ):
        assert MATRIX[key].ucum_code in ("{score}", "1"), f"{key} must be score-typed"


def test_blood_pressure_components_present() -> None:
    assert MATRIX["garmin.blood_pressure_systolic"].code == "8480-6"
    assert MATRIX["garmin.blood_pressure_diastolic"].code == "8462-4"


def test_hrv_is_rmssd_not_sdnn() -> None:
    """RMSSD must NOT be mapped to LOINC 80404-7 (that is SDNN)."""
    d = MATRIX["garmin.hrv_rmssd"]
    assert d.code_system == CS.HRV
    assert d.code == "rmssd"
    assert d.code != "80404-7"  # must not be coded as SDNN
    assert d.ucum_code == "ms"


def test_ucum_table_has_no_orphans_used() -> None:
    """Every UCUM code referenced by the matrix exists in the vetted table."""
    used = {d.ucum_code for d in MATRIX.values() if d.ucum_code}
    orphan = used - set(VALID_UCUM)
    assert not orphan, f"matrix references unvetted UCUM: {sorted(orphan)}"


def test_official_coverage_ratio_reported(capsys: pytest.CaptureFixture[str]) -> None:
    total = len(MATRIX)
    official = sum(1 for d in MATRIX.values() if d.is_official)
    local = total - official
    # This is informational, not a hard gate: local codes are a first-class,
    # standard-compliant outcome for proprietary metrics.
    print(f"\nCOVERAGE: {total} metrics | {official} LOINC | {local} local (crosswalked)")
    assert total == official + local
