"""Deterministic (no-LLM) lab-report parser: line grammar, dates, coverage stats."""

from __future__ import annotations

from datetime import date

from garmindash.ingest.labs.fallback import parse_deterministic

LABCORP_STYLE = """\
Laboratory Corporation of America
Patient: OWNER, TEST   DOB: 01/01/1990
Date Collected: 06/15/2026

TEST                      RESULT   FLAG   UNITS     REFERENCE INTERVAL
Glucose                   95              mg/dL     70-99
Hemoglobin A1c            5.9      H      %         4.0-5.6
Cholesterol, Total        212      H      mg/dL     100-199
HDL Cholesterol           58              mg/dL     >39
Triglycerides             88              mg/dL     0-149
LDL Cholesterol Calc      136      H      mg/dL     0-99
TSH                       2.31            uIU/mL    0.45-4.5
Vitamin D, 25-Hydroxy     31.4            ng/mL     30-100
Mystery Analyte XQ-12     7.7             mg/dL     1-10
"""

QUEST_STYLE = """\
Quest Diagnostics
Collected: 06/20/2026
TEST NAME            OUT OF RANGE   IN RANGE   REFERENCE RANGE
FERRITIN                            142        38-380 ng/mL
IRON                 38 L                      50-180 ug/dL
"""


def test_parses_known_analytes_and_skips_unknown() -> None:
    fb = parse_deterministic(LABCORP_STYLE)
    names = {a.analyte_name.lower() for a in fb.report.analytes}
    assert "glucose" in names
    assert any("hemoglobin a1c" in n for n in names)
    # Unknown analyte is not guessed at — surfaced for review instead.
    assert not any("mystery" in n for n in names)
    assert any("Mystery" in u for u in fb.unmatched)


def test_longest_synonym_wins() -> None:
    fb = parse_deterministic("Hemoglobin A1c 5.6 % 4.0-5.6\nHemoglobin 14.9 g/dL 13.0-17.7")
    by_name = {a.analyte_name: a for a in fb.report.analytes}
    assert by_name["Hemoglobin A1c"].value == 5.6
    assert by_name["Hemoglobin"].value == 14.9


def test_values_units_flags_ranges_extracted() -> None:
    fb = parse_deterministic(LABCORP_STYLE)
    rows = {a.analyte_name: a for a in fb.report.analytes}
    a1c = rows["Hemoglobin A1c"]
    assert a1c.value == 5.9
    assert a1c.flag == "H"
    assert a1c.unit == "%"
    assert a1c.reference_range.low == 4.0
    assert a1c.reference_range.high == 5.6
    hdl = rows["HDL Cholesterol"]
    assert hdl.reference_range.low == 39.0  # one-sided ">39"
    assert hdl.reference_range.high is None


def test_flag_never_taken_from_unit_letters() -> None:
    # 'mmol/L' must not read as an L flag (token-exact matching).
    fb = parse_deterministic("Potassium 4.4 mmol/L 3.5-5.3")
    (row,) = fb.report.analytes
    assert row.flag is None
    assert row.unit == "mmol/L"


def test_labeled_collection_date_parsed_dob_ignored() -> None:
    fb = parse_deterministic(LABCORP_STYLE)
    assert fb.report.report_date == date(2026, 6, 15)


def test_no_labeled_date_means_none() -> None:
    fb = parse_deterministic("Glucose 95 mg/dL 70-99\nPrinted 01/02/2026")
    assert fb.report.report_date is None


def test_quest_layout_and_out_of_range_flag() -> None:
    fb = parse_deterministic(QUEST_STYLE)
    rows = {a.analyte_name.lower(): a for a in fb.report.analytes}
    assert rows["ferritin"].value == 142.0
    assert rows["iron"].value == 38.0
    assert rows["iron"].flag == "L"
    assert fb.report.report_date == date(2026, 6, 20)


def test_qualitative_value() -> None:
    # No numeric result: qualitative word becomes value_text.
    fb = parse_deterministic("Glucose Negative")
    (row,) = fb.report.analytes
    assert row.value is None
    assert row.value_text.lower() == "negative"


def test_header_and_comment_lines_ignored() -> None:
    fb = parse_deterministic("TEST RESULT UNITS\nPlease fast for 12 hours.\n\n")
    assert fb.report.analytes == []
    assert fb.unmatched == []
