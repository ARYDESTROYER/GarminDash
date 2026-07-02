"""Pure-logic tests for idempotency keys, JCS canonical JSON, and the priority guard.

NO database. Covers: canonical JSON stability/sorting, dedup-key determinism, the
observation dedup tuple, and the priority-guard decision function.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.repository.idempotency import (
    SOURCE_PRIORITY,
    canonical_json,
    jcs_canonical,
    lab_ingest_key,
    observation_dedup_tuple,
    priority_wins,
    resolve_source_priority,
    sha256_hex,
)

# --------------------------------------------------------------------------- #
# Canonical JSON: stability + sorting
# --------------------------------------------------------------------------- #


def test_canonical_json_sorts_keys():
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'


def test_canonical_json_is_insertion_order_independent():
    a = canonical_json({"x": 1, "y": 2, "z": 3})
    b = canonical_json({"z": 3, "y": 2, "x": 1})
    assert a == b


def test_canonical_json_no_insignificant_whitespace():
    out = canonical_json({"a": [1, 2, {"c": 3}]})
    assert " " not in out
    assert out == '{"a":[1,2,{"c":3}]}'


def test_canonical_json_nested_sorting():
    out = canonical_json({"outer": {"b": 1, "a": 2}})
    assert out == '{"outer":{"a":2,"b":1}}'


def test_jcs_canonical_is_alias():
    obj = {"k": [1, "two", None, True]}
    assert jcs_canonical(obj) == canonical_json(obj)


def test_canonical_json_literals():
    assert canonical_json(None) == "null"
    assert canonical_json(True) == "true"
    assert canonical_json(False) == "false"


def test_canonical_json_bool_not_number():
    # bool is a subclass of int; must render as literal, not 1/0.
    assert canonical_json({"flag": True}) == '{"flag":true}'
    assert canonical_json({"flag": False}) == '{"flag":false}'


def test_canonical_json_integral_float_has_no_dot_zero():
    assert canonical_json(1.0) == "1"
    assert canonical_json({"v": 5.0}) == '{"v":5}'


def test_canonical_json_fractional_float():
    assert canonical_json(1.5) == "1.5"


def test_canonical_json_string_escaping():
    assert canonical_json('a"b\\c') == '"a\\"b\\\\c"'
    assert canonical_json("tab\there") == '"tab\\there"'
    assert canonical_json("\n") == '"\\n"'


def test_canonical_json_control_char_lowercase_hex():
    assert canonical_json("\x01") == '"\\u0001"'


def test_canonical_json_rejects_nan_inf():
    with pytest.raises(ValueError):
        canonical_json(float("nan"))
    with pytest.raises(ValueError):
        canonical_json(float("inf"))


def test_canonical_json_rejects_non_string_keys():
    with pytest.raises(TypeError):
        canonical_json({1: "a"})


def test_canonical_json_datetime_and_date():
    d = date(2026, 7, 2)
    dt = datetime(2026, 7, 2, 12, 30, tzinfo=UTC)
    assert canonical_json(d) == '"2026-07-02"'
    assert canonical_json({"t": dt}) == f'{{"t":"{dt.isoformat()}"}}'


def test_canonical_json_utf16_key_ordering():
    # Non-ASCII key ordering must be deterministic (UTF-16 code-unit order).
    out = canonical_json({"é": 1, "a": 2, "z": 3})
    # 'a','z' are ASCII (< 0x80) and sort before 'é' (0xE9).
    assert out == '{"a":2,"z":3,"é":1}'


@given(
    st.dictionaries(
        st.text(min_size=1, max_size=8),
        st.one_of(st.integers(), st.booleans(), st.none(), st.text(max_size=8)),
        max_size=6,
    )
)
def test_canonical_json_is_valid_json_and_roundtrips_keys(d):
    out = canonical_json(d)
    parsed = json.loads(out)
    assert parsed == d


@given(st.dictionaries(st.text(min_size=1, max_size=6), st.integers(), min_size=1, max_size=6))
def test_canonical_json_key_order_is_sorted(d):
    out = canonical_json(d)
    parsed_keys = list(json.loads(out).keys())
    # json preserves insertion order of the canonical string, so keys must appear
    # sorted — by UTF-16 code units per RFC 8785 §3.2.3 (this differs from
    # Python's code-point sort only for astral-plane keys, e.g. U+10000 sorts
    # before U+E000 because its surrogate pair starts at 0xD800).
    assert parsed_keys == sorted(d.keys(), key=lambda s: list(s.encode("utf-16-be")))


@given(st.lists(st.integers(), max_size=8))
def test_canonical_json_stable_across_calls(lst):
    assert canonical_json(lst) == canonical_json(list(lst))


# --------------------------------------------------------------------------- #
# sha256 helper
# --------------------------------------------------------------------------- #


def test_sha256_hex_str_and_bytes_agree():
    assert sha256_hex("abc") == sha256_hex(b"abc")
    assert len(sha256_hex("abc")) == 64


# --------------------------------------------------------------------------- #
# Lab ingest key: determinism + sensitivity
# --------------------------------------------------------------------------- #


def _base_lab_kwargs():
    return {
        "patient_id": "1",
        "code_system": "http://loinc.org",
        "code": "4548-4",
        "effective": date(2026, 6, 1),
        "value": 5.4,
        "unit": "%",
    }


def test_lab_ingest_key_is_deterministic():
    k1 = lab_ingest_key(**_base_lab_kwargs())
    k2 = lab_ingest_key(**_base_lab_kwargs())
    assert k1 == k2
    assert len(k1) == 64


def test_lab_ingest_key_date_truncates_time():
    dt_kwargs = _base_lab_kwargs()
    dt_kwargs["effective"] = datetime(2026, 6, 1, 8, 15, tzinfo=UTC)
    assert lab_ingest_key(**dt_kwargs) == lab_ingest_key(**_base_lab_kwargs())


def test_lab_ingest_key_iso_string_effective():
    s_kwargs = _base_lab_kwargs()
    s_kwargs["effective"] = "2026-06-01T23:59:59+00:00"
    assert lab_ingest_key(**s_kwargs) == lab_ingest_key(**_base_lab_kwargs())


def test_lab_ingest_key_changes_on_value():
    a = lab_ingest_key(**_base_lab_kwargs())
    diff = _base_lab_kwargs()
    diff["value"] = 5.5
    assert lab_ingest_key(**diff) != a


def test_lab_ingest_key_changes_on_code():
    a = lab_ingest_key(**_base_lab_kwargs())
    diff = _base_lab_kwargs()
    diff["code"] = "2345-7"
    assert lab_ingest_key(**diff) != a


def test_lab_ingest_key_optional_fields_change_key_only_when_present():
    a = lab_ingest_key(**_base_lab_kwargs())
    with_specimen = lab_ingest_key(**_base_lab_kwargs(), specimen="serum")
    with_component = lab_ingest_key(**_base_lab_kwargs(), component_key="c1")
    assert a != with_specimen
    assert a != with_component
    assert with_specimen != with_component


def test_lab_ingest_key_patient_int_and_str_agree():
    int_kwargs = _base_lab_kwargs()
    int_kwargs["patient_id"] = 1
    assert lab_ingest_key(**int_kwargs) == lab_ingest_key(**_base_lab_kwargs())


# --------------------------------------------------------------------------- #
# ONE canonical ingest-key implementation (invariant)
#
# ``lab_ingest_key`` is the single source of truth; the pipeline's ``dedup_key``
# is an argument-shape adapter that MUST delegate to it. These tests pin that
# both call sites produce byte-identical keys for the same analyte row, so the
# Postgres upsert, the in-process mock store, and the FHIR identifier can never
# disagree about what "the same row" means.
# --------------------------------------------------------------------------- #


def test_pipeline_dedup_key_matches_lab_ingest_key():
    from garmindash.ingest.labs.pipeline import dedup_key

    assert dedup_key(
        patient_id="1",
        loinc_code="4548-4",
        code_system="http://loinc.org",
        effective=datetime(2026, 6, 1, 8, 15, tzinfo=UTC),  # time truncates away
        value=5.4,
        value_text=None,
        unit="%",
    ) == lab_ingest_key(**_base_lab_kwargs())


def test_pipeline_dedup_key_matches_with_specimen():
    from garmindash.ingest.labs.pipeline import dedup_key

    assert dedup_key(
        patient_id="1",
        loinc_code="4548-4",
        code_system="http://loinc.org",
        effective=datetime(2026, 6, 1, tzinfo=UTC),
        value=5.4,
        value_text=None,
        unit="%",
        specimen="serum",
    ) == lab_ingest_key(**_base_lab_kwargs(), specimen="serum")


def test_pipeline_dedup_key_qualitative_folds_value_text_into_value():
    from garmindash.ingest.labs.pipeline import dedup_key

    k = dedup_key(
        patient_id="1",
        loinc_code="5778-6",
        code_system="http://loinc.org",
        effective=datetime(2026, 6, 1, tzinfo=UTC),
        value=None,
        value_text="Negative",
        unit=None,
    )
    assert k == lab_ingest_key(
        patient_id="1",
        code_system="http://loinc.org",
        code="5778-6",
        effective=date(2026, 6, 1),
        value="Negative",
        unit=None,
    )
    # JCS keeps numbers and strings distinct: 5.4 != "5.4" as a key input.
    numeric = _base_lab_kwargs()
    stringy = _base_lab_kwargs()
    stringy["value"] = "5.4"
    assert lab_ingest_key(**numeric) != lab_ingest_key(**stringy)


# --------------------------------------------------------------------------- #
# Observation dedup tuple
# --------------------------------------------------------------------------- #


def test_observation_dedup_tuple_shape():
    t = observation_dedup_tuple(effective_date=date(2026, 7, 2), user_id=1, loinc_code="8867-4")
    assert t == ("2026-07-02", 1, "8867-4", 0)


def test_observation_dedup_tuple_offset_sentinel():
    t = observation_dedup_tuple(
        effective_date=date(2026, 7, 2), user_id=1, loinc_code="8867-4", series_offset=3600
    )
    assert t[3] == 3600


# --------------------------------------------------------------------------- #
# Source priority + guard decision
# --------------------------------------------------------------------------- #


def test_source_priority_constants():
    assert SOURCE_PRIORITY == {
        "connect_api": 20,
        "gdpr_export": 10,
        "lab_pdf": 30,
        "manual": 30,
    }


def test_resolve_source_priority():
    assert resolve_source_priority("connect_api") == 20
    assert resolve_source_priority("gdpr_export") == 10
    assert resolve_source_priority("lab_pdf") == 30
    assert resolve_source_priority("manual") == 30


def test_resolve_source_priority_unknown_raises():
    with pytest.raises(KeyError):
        resolve_source_priority("nope")


def test_priority_guard_gdpr_cannot_overwrite_connect():
    # gdpr (10) must NOT overwrite a corrected connect_api (20) day.
    assert priority_wins(incoming_priority=10, existing_priority=20) is False


def test_priority_guard_connect_overwrites_gdpr():
    assert priority_wins(incoming_priority=20, existing_priority=10) is True


def test_priority_guard_lab_manual_always_wins():
    # lab/manual (30) beats both connect (20) and gdpr (10).
    assert priority_wins(incoming_priority=30, existing_priority=20) is True
    assert priority_wins(incoming_priority=30, existing_priority=10) is True


def test_priority_guard_nothing_overwrites_manual():
    assert priority_wins(incoming_priority=20, existing_priority=30) is False
    assert priority_wins(incoming_priority=10, existing_priority=30) is False


def test_priority_guard_equal_wins_idempotent_reimport():
    # Same-source re-import (>= guard) is a harmless no-op overwrite with equal data.
    assert priority_wins(incoming_priority=20, existing_priority=20) is True


@given(st.integers(min_value=0, max_value=100), st.integers(min_value=0, max_value=100))
def test_priority_guard_matches_sql_semantics(incoming, existing):
    # Python guard must exactly mirror SQL "EXCLUDED >= observation".
    assert priority_wins(incoming_priority=incoming, existing_priority=existing) == (
        incoming >= existing
    )
