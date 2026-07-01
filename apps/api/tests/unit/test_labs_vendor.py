"""Unit tests for the PURE vendor detector + column-profile selection.

No heavy imports at collection: only the pure classifier in
``garmindash.ingest.labs.extract`` is exercised.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from garmindash.ingest.labs.extract import (
    Vendor,
    column_profile,
    detect_vendor,
    map_headers,
    select_profile,
)

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "labs"


def _load(name: str) -> str:
    return (_FIXTURES / name).read_text(encoding="utf-8")


def test_detect_labcorp() -> None:
    assert detect_vendor(_load("labcorp_cmp_lipid.txt")) is Vendor.LABCORP


def test_detect_quest() -> None:
    assert detect_vendor(_load("quest_out_of_range.txt")) is Vendor.QUEST


def test_detect_lis() -> None:
    assert detect_vendor(_load("lis_cbc.txt")) is Vendor.LIS


def test_detect_empty_is_unknown() -> None:
    assert detect_vendor("") is Vendor.UNKNOWN
    assert detect_vendor("some random text with no vendor markers") is Vendor.UNKNOWN


def test_labcorp_brand_beats_out_of_range_text() -> None:
    # A LabCorp report that happens to mention 'out of range' must stay LabCorp.
    text = "Laboratory Corporation of America\nout of range in range flag"
    assert detect_vendor(text) is Vendor.LABCORP


def test_quest_detected_by_columns_without_brand() -> None:
    text = "Patient Report\nTEST  IN RANGE  OUT OF RANGE  REFERENCE RANGE"
    assert detect_vendor(text) is Vendor.QUEST


def test_labcorp_profile_uses_flag_column() -> None:
    prof = column_profile(Vendor.LABCORP)
    assert prof.flag_in_column is True
    assert prof.flag_by_placement is False


def test_quest_profile_uses_placement_not_flag_letter() -> None:
    # SAFETY-CRITICAL: Quest abnormality is column placement, never an H/L letter.
    prof = column_profile(Vendor.QUEST)
    assert prof.flag_by_placement is True
    assert prof.flag_in_column is False
    assert prof.out_of_range_header == "out of range"


def test_lis_profile_uses_flag_column() -> None:
    prof = column_profile(Vendor.LIS)
    assert prof.flag_in_column is True


def test_select_profile_from_text() -> None:
    prof = select_profile(_load("quest_out_of_range.txt"))
    assert prof.vendor is Vendor.QUEST


def test_map_headers_quest_finds_out_of_range_by_keyword() -> None:
    prof = column_profile(Vendor.QUEST)
    headers = ["Test Name", "In Range", "Out of Range", "Reference Range", "Units", "Lab"]
    mapping = map_headers(headers, prof)
    assert mapping["analyte"] == 0
    assert mapping["in_range"] == 1
    assert mapping["out_of_range"] == 2
    assert mapping["reference"] == 3
    # Placement of the out-of-range column is discovered by header keyword,
    # never assumed by fixed index.
    assert mapping["unit"] == 4


def test_map_headers_labcorp_flag_column() -> None:
    prof = column_profile(Vendor.LABCORP)
    headers = ["Test", "Result", "Flag", "Units", "Reference Interval", "Lab"]
    mapping = map_headers(headers, prof)
    assert mapping["analyte"] == 0
    assert mapping["value"] == 1
    assert mapping["flag"] == 2
    assert mapping["unit"] == 3
    assert mapping["reference"] == 4


def test_map_headers_reordered_columns() -> None:
    # Column order changed: mapping must follow keywords, not positions.
    prof = column_profile(Vendor.LABCORP)
    headers = ["Reference Interval", "Units", "Flag", "Result", "Test"]
    mapping = map_headers(headers, prof)
    assert mapping["reference"] == 0
    assert mapping["unit"] == 1
    assert mapping["flag"] == 2
    assert mapping["value"] == 3
    assert mapping["analyte"] == 4


@pytest.mark.parametrize(
    "text,expected",
    [
        ("LABCORP patient copy", Vendor.LABCORP),
        ("QUEST DIAGNOSTICS INCORPORATED", Vendor.QUEST),
        ("Meditech Laboratory Information System", Vendor.LIS),
    ],
)
def test_detect_case_insensitive(text: str, expected: Vendor) -> None:
    assert detect_vendor(text) is expected
