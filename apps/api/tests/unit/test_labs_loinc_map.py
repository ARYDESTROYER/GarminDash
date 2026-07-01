"""Unit tests for the PURE LOINC override-map resolver.

Only the deterministic override path is tested here; rapidfuzz is NOT imported
at collection (the fallback lazily imports it inside ``resolve``).
"""

from __future__ import annotations

import pytest

from garmindash.fhir import codesystems as CS
from garmindash.ingest.labs.loinc_map import resolve_override


@pytest.mark.parametrize(
    "name,loinc",
    [
        ("Hemoglobin A1c", "4548-4"),
        ("HbA1c", "4548-4"),
        ("A1C", "4548-4"),
        ("HGB A1C", "4548-4"),
        ("Glucose", "2345-7"),
        ("Fasting Glucose", "2345-7"),
        ("Cholesterol, Total", "2093-3"),
        ("Total Cholesterol", "2093-3"),
        ("HDL Cholesterol", "2085-9"),
        ("LDL Cholesterol Calc", "13457-7"),
        ("Triglycerides", "2571-8"),
        ("Creatinine", "2160-0"),
        ("eGFR", "62238-1"),
        ("AST (SGOT)", "1920-8"),
        ("ALT (SGPT)", "1742-6"),
        ("TSH", "3016-3"),
        ("Free T4", "3024-7"),
        ("Sodium", "2951-2"),
        ("Potassium", "2823-3"),
        ("WBC", "6690-2"),
        ("Platelet Count", "777-3"),
        ("Vitamin D, 25-OH", "1989-3"),
        ("Vitamin B12", "2132-9"),
        ("hs-CRP", "30522-7"),
        ("PSA", "2857-1"),
        ("Ferritin", "2276-4"),
    ],
)
def test_override_resolves_common_synonyms(name: str, loinc: str) -> None:
    m = resolve_override(name)
    assert m is not None, f"{name!r} should resolve via override map"
    assert m.loinc_code == loinc
    assert m.code_system == CS.LOINC
    assert m.score == 1.0
    assert m.source == "override"


def test_override_case_and_punctuation_insensitive() -> None:
    a = resolve_override("hemoglobin a1c")
    b = resolve_override("Hemoglobin A1c")
    c = resolve_override("HEMOGLOBIN  A1C")
    assert a is not None and b is not None and c is not None
    assert a.loinc_code == b.loinc_code == c.loinc_code == "4548-4"


def test_override_miss_returns_none() -> None:
    assert resolve_override("Unobtanium Level") is None
    assert resolve_override("") is None


def test_override_maps_to_valid_metric_key() -> None:
    from garmindash.coverage.matrix import MATRIX

    m = resolve_override("Glucose")
    assert m is not None
    assert m.metric_key in MATRIX
    assert MATRIX[m.metric_key].code == "2345-7"


def test_all_override_targets_exist_in_matrix() -> None:
    # Every override must point at a real coverage-matrix lab row.
    from garmindash.coverage.matrix import MATRIX
    from garmindash.ingest.labs.loinc_map import _OVERRIDES

    for key in set(_OVERRIDES.values()):
        assert key.value in MATRIX
        assert MATRIX[key.value].category == "laboratory"
