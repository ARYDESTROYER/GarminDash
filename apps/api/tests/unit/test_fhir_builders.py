"""Unit tests for the FHIR R4 resource builders + local naming resources."""

from __future__ import annotations

from datetime import UTC, date, datetime

from garmindash.coverage.matrix import get
from garmindash.fhir import codesystems as CS
from garmindash.fhir.diagnostic_report import (
    assemble_lab_bundle,
    build_diagnostic_report,
    build_document_reference,
    build_specimen,
)
from garmindash.fhir.naming import (
    all_naming_resources,
    local_codesystems,
    local_naming_system,
)
from garmindash.fhir.observation import (
    build_bp_observation,
    build_observation,
    deterministic_id,
)

_T = datetime(2026, 7, 1, 12, 0, tzinfo=UTC)
_D = date(2026, 7, 1)


def test_build_observation_quantity_has_ucum() -> None:
    defn = get("garmin.heart_rate")
    obs = build_observation(defn, value=62, effective_time=_T, effective_date=_D)
    assert obs["resourceType"] == "Observation"
    assert obs["status"] == "final"
    assert obs["category"][0]["coding"][0]["system"] == CS.OBSERVATION_CATEGORY
    assert obs["category"][0]["coding"][0]["code"] == "vital-signs"
    coding = obs["code"]["coding"][0]
    assert coding["system"] == CS.LOINC
    assert coding["code"] == "8867-4"
    vq = obs["valueQuantity"]
    assert vq["value"] == 62
    assert vq["system"] == CS.UCUM
    assert vq["code"] == "/min"
    assert vq["unit"]  # human display present
    assert obs["subject"]["reference"] == "Patient/patient-1"
    assert obs["effectiveDateTime"] == _T.isoformat()


def test_build_observation_reference_range_and_interpretation() -> None:
    defn = get("lab.hba1c")
    interp = {"coding": [{"system": CS.INTERPRETATION, "code": "H", "display": "High"}]}
    obs = build_observation(
        defn,
        value=7.2,
        effective_time=_T,
        effective_date=_D,
        interpretation=interp,
        reference_low=4.0,
        reference_high=5.6,
    )
    rr = obs["referenceRange"][0]
    assert rr["low"]["value"] == 4.0
    assert rr["high"]["value"] == 5.6
    assert rr["low"]["code"] == "%"
    assert obs["interpretation"][0]["coding"][0]["code"] == "H"


def test_build_observation_categorical_uses_value_string() -> None:
    defn = get("garmin.training_status")
    obs = build_observation(
        defn, value_text="productive", effective_time=_T, effective_date=_D
    )
    assert obs["valueString"] == "productive"
    assert "valueQuantity" not in obs


def test_hrv_observation_has_method() -> None:
    defn = get("garmin.hrv_rmssd")
    obs = build_observation(defn, value=42, effective_time=_T, effective_date=_D)
    assert obs["method"]["text"] == "rMSSD"
    assert obs["code"]["coding"][0]["system"] == CS.HRV


def test_bp_observation_has_two_components_no_top_value() -> None:
    obs = build_bp_observation(
        118, 76, effective_time=_T, effective_date=_D
    )
    assert obs["code"]["coding"][0]["code"] == "85354-9"
    assert "valueQuantity" not in obs  # obs-7: no top-level value[x]
    assert "valueString" not in obs
    comps = obs["component"]
    assert len(comps) == 2
    assert comps[0]["code"]["coding"][0]["code"] == "8480-6"
    assert comps[0]["valueQuantity"]["code"] == "mm[Hg]"
    assert comps[1]["code"]["coding"][0]["code"] == "8462-4"
    assert comps[1]["valueQuantity"]["value"] == 76


def test_deterministic_id_stable_across_calls() -> None:
    defn = get("garmin.heart_rate")
    o1 = build_observation(defn, value=60, effective_time=_T, effective_date=_D)
    o2 = build_observation(defn, value=99, effective_time=_T, effective_date=_D)
    # id keyed only on subject+code+instant, not value -> stable / dedup anchor.
    assert o1["id"] == o2["id"]
    expected = deterministic_id(
        subject_id="patient-1", code="8867-4", iso_instant=_T.isoformat()
    )
    assert o1["id"] == expected


def test_deterministic_id_differs_by_code() -> None:
    a = deterministic_id(subject_id="patient-1", code="8867-4", iso_instant=_T.isoformat())
    b = deterministic_id(subject_id="patient-1", code="40443-4", iso_instant=_T.isoformat())
    assert a != b


def test_lab_bundle_is_transaction_with_matching_entry_count() -> None:
    glu = build_observation(
        get("lab.glucose"), value=90, effective_time=_T, effective_date=_D
    )
    hba1c = build_observation(
        get("lab.hba1c"), value=5.4, effective_time=_T, effective_date=_D
    )
    specimen = build_specimen(collected=_T)
    doc = build_document_reference(url="Binary/report-1")
    report = build_diagnostic_report(
        [],
        code={"coding": [{"system": CS.LOINC, "code": "24323-8", "display": "CMP"}]},
        effective=_T,
    )
    bundle = assemble_lab_bundle(
        diagnostic_report=report,
        observations=[glu, hba1c],
        specimen=specimen,
        document_reference=doc,
    )
    assert bundle["resourceType"] == "Bundle"
    assert bundle["type"] == "transaction"
    # 2 observations + 1 specimen + 1 doc-ref + 1 report = 5
    assert len(bundle["entry"]) == 5
    for entry in bundle["entry"]:
        assert entry["fullUrl"].startswith("urn:uuid:")
        assert entry["request"]["method"] == "POST"

    # report references point at the observation urn:uuids in the bundle.
    report_entry = next(
        e for e in bundle["entry"] if e["resource"]["resourceType"] == "DiagnosticReport"
    )
    refs = {r["reference"] for r in report_entry["resource"]["result"]}
    obs_urns = {
        e["fullUrl"] for e in bundle["entry"] if e["resource"]["resourceType"] == "Observation"
    }
    assert refs == obs_urns


def test_lab_bundle_minimal_report_plus_one_obs() -> None:
    obs = build_observation(
        get("lab.glucose"), value=90, effective_time=_T, effective_date=_D
    )
    report = build_diagnostic_report(
        [],
        code={"coding": [{"system": CS.LOINC, "code": "2345-7", "display": "Glucose"}]},
        effective=_T,
    )
    bundle = assemble_lab_bundle(diagnostic_report=report, observations=[obs])
    assert len(bundle["entry"]) == 2


def test_specimen_has_collected_datetime() -> None:
    spec = build_specimen(collected=_T)
    assert spec["resourceType"] == "Specimen"
    assert spec["collection"]["collectedDateTime"] == _T.isoformat()
    assert spec["type"]["coding"][0]["system"] == CS.SNOMED


def test_diagnostic_report_category_is_lab() -> None:
    report = build_diagnostic_report(
        ["Observation/x"],
        code={"coding": [{"system": CS.LOINC, "code": "24323-8", "display": "CMP"}]},
        effective=_T,
    )
    cat = report["category"][0]["coding"][0]
    assert cat["system"] == CS.V2_0074
    assert cat["code"] == "LAB"
    assert report["status"] == "final"
    assert report["effectiveDateTime"] == _T.isoformat()


def test_local_codesystems_from_matrix() -> None:
    systems = local_codesystems()
    assert len(systems) == 4
    urls = {s["url"] for s in systems}
    assert urls == {CS.GARMIN_METRICS, CS.DERIVED_METRICS, CS.HRV, CS.SLEEP}
    garmin = next(s for s in systems if s["url"] == CS.GARMIN_METRICS)
    assert garmin["resourceType"] == "CodeSystem"
    assert garmin["content"] == "complete"
    codes = {c["code"] for c in garmin["concept"]}
    assert "GD-BODYBATTERY" in codes
    assert garmin["count"] == len(garmin["concept"])


def test_naming_system_registers_all_local_urls() -> None:
    ns = local_naming_system()
    assert ns["resourceType"] == "NamingSystem"
    values = {u["value"] for u in ns["uniqueId"]}
    assert {CS.GARMIN_METRICS, CS.DERIVED_METRICS, CS.HRV, CS.SLEEP} <= values


def test_all_naming_resources_bundle() -> None:
    res = all_naming_resources()
    types = [r["resourceType"] for r in res]
    assert types.count("CodeSystem") == 4
    assert types.count("NamingSystem") == 1
