"""Unit tests for the PURE deterministic Layer-2 normalization + the schema.

No heavy imports at collection (no rapidfuzz/pdfplumber/LLM gateway).
"""

from __future__ import annotations

from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.fhir.ucum import is_valid_ucum
from garmindash.ingest.labs.parse import (
    canonical_ucum,
    compute_flag,
    normalize_row,
    parse_reference_range,
)
from garmindash.ingest.labs.schema import (
    AnalyteRow,
    LabReport,
    ReferenceRange,
    strict_json_schema,
)


# --------------------------- schema validation ---------------------------- #
def test_exactly_one_of_value_or_text_ok_numeric() -> None:
    r = AnalyteRow(analyte_name="Glucose", value=105, unit="mg/dL")
    assert r.value == 105
    assert r.value_text is None


def test_exactly_one_of_value_or_text_ok_text() -> None:
    r = AnalyteRow(analyte_name="HIV", value_text="Non-reactive")
    assert r.value is None
    assert r.value_text == "Non-reactive"


def test_both_value_and_text_rejected() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        AnalyteRow(analyte_name="Glucose", value=105, value_text="high")


def test_neither_value_nor_text_rejected() -> None:
    with pytest.raises(ValueError, match="exactly one"):
        AnalyteRow(analyte_name="Glucose", unit="mg/dL")


def test_flag_enum_restricted() -> None:
    AnalyteRow(analyte_name="X", value=1, flag="HH")
    with pytest.raises(ValueError):
        AnalyteRow(analyte_name="X", value=1, flag="ZZ")


def test_strict_schema_forbids_additional_and_requires_all() -> None:
    schema = strict_json_schema()
    defs = schema["$defs"]
    analyte = defs["AnalyteRow"]
    assert analyte["additionalProperties"] is False
    assert set(analyte["required"]) == set(analyte["properties"].keys())
    rr = defs["ReferenceRange"]
    assert rr["additionalProperties"] is False
    assert set(rr["required"]) == set(rr["properties"].keys())
    # top-level object too
    assert schema["additionalProperties"] is False


def test_strict_schema_is_a_copy() -> None:
    a = strict_json_schema()
    a["properties"]["analytes"] = "mutated"
    b = strict_json_schema()
    assert b["properties"]["analytes"] != "mutated"


# --------------------------- UCUM canonicalization ------------------------ #
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("mg/dL", "mg/dL"),
        ("mg/dl", "mg/dL"),
        ("MG/DL", "mg/dL"),
        ("mmol/L", "mmol/L"),
        ("mEq/L", "mmol/L"),
        ("%", "%"),
        ("percent", "%"),
        ("mIU/L", "m[IU]/L"),
        ("uIU/mL", "u[IU]/mL"),
        ("K/uL", "10*3/uL"),
        ("10^3/uL", "10*3/uL"),
        ("10*3/uL", "10*3/uL"),
        ("M/uL", "10*6/uL"),
        ("U/L", "U/L"),
        ("IU/L", "U/L"),
        ("ng/mL", "ng/mL"),
        ("mcg/L", "ug/L"),
    ],
)
def test_canonical_ucum(raw: str, expected: str) -> None:
    got = canonical_ucum(raw)
    assert got == expected
    # every canonical output must be a vetted UCUM code the spine will accept
    assert is_valid_ucum(got)


def test_canonical_ucum_unknown_returns_none() -> None:
    assert canonical_ucum("banana") is None
    assert canonical_ucum("bogus/unit") is None


def test_canonical_ucum_none_input() -> None:
    assert canonical_ucum(None) is None


# --------------------------- reference-range parsing ---------------------- #
def test_two_sided_range() -> None:
    rr = parse_reference_range("3.5-5.0")
    assert rr.low == 3.5
    assert rr.high == 5.0
    assert rr.low_inclusive and rr.high_inclusive


def test_two_sided_unicode_endash() -> None:
    # en-dash (U+2013) must be normalized before parsing.
    rr = parse_reference_range("65–99")
    assert rr.low == 65.0
    assert rr.high == 99.0


def test_two_sided_minus_sign_char() -> None:
    rr = parse_reference_range("0.76−1.27")  # U+2212 minus sign
    assert rr.low == 0.76
    assert rr.high == 1.27


def test_less_than() -> None:
    rr = parse_reference_range("<200")
    assert rr.low is None
    assert rr.high == 200.0
    assert rr.high_inclusive is False
    assert rr.text == "<200"


def test_less_than_or_equal() -> None:
    rr = parse_reference_range("<=5.7")
    assert rr.high == 5.7
    assert rr.high_inclusive is True


def test_greater_than() -> None:
    rr = parse_reference_range(">40")
    assert rr.low == 40.0
    assert rr.low_inclusive is False
    assert rr.high is None


def test_greater_than_or_equal_unicode() -> None:
    rr = parse_reference_range("≥60")  # ≥60
    assert rr.low == 60.0
    assert rr.low_inclusive is True


def test_categorical_range_preserved_verbatim() -> None:
    rr = parse_reference_range("Negative")
    assert rr.low is None and rr.high is None
    assert rr.text == "Negative"


def test_empty_range() -> None:
    rr = parse_reference_range("")
    assert rr.low is None and rr.high is None and rr.text is None
    assert parse_reference_range(None).text is None


# --------------------------- flag recomputation --------------------------- #
def test_flag_high() -> None:
    assert compute_flag(105, ReferenceRange(low=65, high=99)) == "H"


def test_flag_low() -> None:
    assert compute_flag(3.0, ReferenceRange(low=3.5, high=5.2)) == "L"


def test_flag_normal() -> None:
    assert compute_flag(4.2, ReferenceRange(low=3.5, high=5.2)) == "N"


def test_flag_on_inclusive_bound_is_normal() -> None:
    assert compute_flag(99, ReferenceRange(low=65, high=99)) == "N"


def test_flag_on_exclusive_upper_bound_is_high() -> None:
    assert compute_flag(200, ReferenceRange(high=200, high_inclusive=False)) == "H"


def test_flag_no_value_or_bound_is_none() -> None:
    assert compute_flag(None, ReferenceRange(low=1, high=2)) is None
    assert compute_flag(5, ReferenceRange()) is None


def test_flag_one_sided_upper() -> None:
    assert compute_flag(250, ReferenceRange(high=200, high_inclusive=False)) == "H"
    assert compute_flag(150, ReferenceRange(high=200, high_inclusive=False)) == "N"


# --------------------------- normalize_row -------------------------------- #
def test_normalize_row_recomputes_flag_and_ucum() -> None:
    row = AnalyteRow(
        analyte_name="Glucose",
        value=105,
        unit="mg/dL",
        reference_range=ReferenceRange(low=65, high=99),
        flag="H",
    )
    nr = normalize_row(row)
    assert nr.ucum_unit == "mg/dL"
    assert nr.computed_flag == "H"
    assert nr.flag == "H"
    assert nr.needs_review is False


def test_normalize_row_flag_mismatch_flags_review() -> None:
    # Printed says Normal but value is out of range -> trust neither, review.
    row = AnalyteRow(
        analyte_name="Glucose",
        value=105,
        unit="mg/dL",
        reference_range=ReferenceRange(low=65, high=99),
        flag="N",
    )
    nr = normalize_row(row)
    assert nr.computed_flag == "H"
    assert nr.needs_review is True
    assert any("flag_mismatch" in r for r in nr.review_reasons)


def test_normalize_row_unknown_unit_flags_review() -> None:
    row = AnalyteRow(
        analyte_name="Glucose",
        value=105,
        unit="banana",
        reference_range=ReferenceRange(low=65, high=99),
    )
    nr = normalize_row(row)
    assert nr.ucum_unit is None
    assert nr.needs_review is True
    assert any("unrecognized_unit" in r for r in nr.review_reasons)


def test_normalize_row_reparses_range_from_text() -> None:
    row = AnalyteRow(
        analyte_name="Cholesterol",
        value=240,
        unit="mg/dL",
        reference_range=ReferenceRange(text="<200"),
    )
    nr = normalize_row(row)
    assert nr.reference_range.high == 200.0
    assert nr.computed_flag == "H"


def test_normalize_row_hh_only_from_explicit_critical() -> None:
    row = AnalyteRow(
        analyte_name="Potassium",
        value=7.0,
        unit="mmol/L",
        reference_range=ReferenceRange(low=3.5, high=5.2),
    )
    # Without critical marker -> H, never HH.
    assert normalize_row(row).flag == "H"
    # With explicit critical marker -> promoted to HH.
    assert normalize_row(row, critical=True).flag == "HH"


def test_normalize_row_ll_from_critical() -> None:
    row = AnalyteRow(
        analyte_name="Potassium",
        value=2.0,
        unit="mmol/L",
        reference_range=ReferenceRange(low=3.5, high=5.2),
    )
    assert normalize_row(row).flag == "L"
    assert normalize_row(row, critical=True).flag == "LL"


def test_normalize_row_qualitative_value_text() -> None:
    row = AnalyteRow(analyte_name="HIV Ab", value_text="Non-reactive")
    nr = normalize_row(row)
    assert nr.value_text == "Non-reactive"
    assert nr.computed_flag is None


def test_lab_report_parses_analytes() -> None:
    rep = LabReport(
        report_date=date(2026, 6, 15),
        lab_name="LabCorp",
        analytes=[
            AnalyteRow(analyte_name="Glucose", value=105, unit="mg/dL"),
            AnalyteRow(analyte_name="HIV", value_text="Negative"),
        ],
    )
    assert len(rep.analytes) == 2


# --------------------------- hypothesis ----------------------------------- #
@given(
    value=st.floats(min_value=-1e6, max_value=1e6, allow_nan=False, allow_infinity=False),
    low=st.floats(min_value=-1e5, max_value=1e5, allow_nan=False, allow_infinity=False),
    high=st.floats(min_value=-1e5, max_value=1e5, allow_nan=False, allow_infinity=False),
)
def test_flag_consistent_with_bounds(value: float, low: float, high: float) -> None:
    if low > high:
        low, high = high, low
    flag = compute_flag(value, ReferenceRange(low=low, high=high))
    if value < low:
        assert flag == "L"
    elif value > high:
        assert flag == "H"
    else:
        assert flag == "N"


@given(
    lo=st.integers(min_value=0, max_value=500),
    hi=st.integers(min_value=0, max_value=500),
)
def test_two_sided_roundtrip(lo: int, hi: int) -> None:
    rr = parse_reference_range(f"{lo}-{hi}")
    assert rr.low == float(lo)
    assert rr.high == float(hi)
