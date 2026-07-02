"""Unit tests for the repository->contract transform adapters (no DB needed)."""

from __future__ import annotations

from datetime import UTC, datetime

from garmindash.api import transform


def test_timeseries_points_shape_and_null_filtering() -> None:
    rows = [
        (datetime(2026, 7, 1, tzinfo=UTC), 60.0),
        (datetime(2026, 7, 2, tzinfo=UTC), None),  # dropped
        (datetime(2026, 7, 3, tzinfo=UTC), 62.5),
    ]
    out = transform.timeseries_points(rows, "8867-4")
    assert out["loinc"] == "8867-4"
    assert out["unit"]  # heart rate has a UCUM unit
    assert len(out["points"]) == 2
    ts, val = out["points"][0]
    assert isinstance(ts, int) and ts > 0
    assert val == 60.0
    # strictly ascending epochs
    assert out["points"][0][0] < out["points"][1][0]


def test_timeseries_handles_naive_datetimes() -> None:
    rows = [(datetime(2026, 7, 1), 5.0)]  # naive -> treated as UTC
    out = transform.timeseries_points(rows, "41950-7")
    assert out["points"][0][1] == 5.0


def test_labs_response_maps_repo_keys_to_contract() -> None:
    rows = [
        {
            "id": 42,
            "analyte_code": "4548-4",
            "value_num": 5.4,
            "value_text": None,
            "unit": "%",
            "reference_low": None,
            "reference_high": 5.7,
            "reference_text": "4.0-5.6",
            "interpretation_flag": "N",
            "collected_at": datetime(2026, 6, 27, tzinfo=UTC),
            "verification_status": "final",
            "gd_confidence": 0.98,
            "specimen": "diabetes",
        }
    ]
    out = transform.labs_response(rows)
    r = out["results"][0]
    assert r["id"] == "42"  # repo row id, stable string (verify targets it)
    assert r["analyte_code"] == "4548-4"
    assert r["display"]  # resolved from the coverage matrix (HbA1c)
    assert r["value"] == 5.4
    assert r["value_text"] is None
    assert r["unit"] == "%"
    assert r["ref_high"] == 5.7
    assert r["ref_text"] == "4.0-5.6"
    assert r["interpretation"] == "N"
    assert r["verification_status"] == "final"
    assert r["confidence"] == 0.98
    assert r["collected_at"].startswith("2026-06-27")
    assert r["panel"] == "diabetes"  # specimen column stores the panel slug


def test_labs_response_row_key_set_is_pinned() -> None:
    out = transform.labs_response([{"analyte_code": "4548-4"}])
    assert set(out["results"][0].keys()) == {
        "id",
        "analyte_code",
        "display",
        "value",
        "value_text",
        "unit",
        "ref_low",
        "ref_high",
        "ref_text",
        "interpretation",
        "collected_at",
        "verification_status",
        "confidence",
        "panel",
    }


def test_labs_response_falls_back_to_text_value() -> None:
    rows = [{"analyte_code": "unknown-x", "value_num": None, "value_text": "POSITIVE"}]
    out = transform.labs_response(rows)
    r = out["results"][0]
    assert r["value"] == "POSITIVE"
    assert r["value_text"] == "POSITIVE"
    # display falls back to the code when not in the matrix
    assert r["display"] == "unknown-x"
    # absent optional columns surface as nulls, never KeyErrors
    assert r["id"] is None
    assert r["panel"] is None
    assert r["ref_text"] is None


def test_display_and_unit_lookup_for_known_codes() -> None:
    assert transform.display_for("718-7")  # Hemoglobin
    assert transform.unit_for("8867-4")  # /min
    assert transform.display_for(None) is None
    assert transform.unit_for(None) is None
