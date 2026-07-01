"""Full lab-pipeline integration test driven by a STUB LLM (no network).

Marked ``integration`` (skipped without docker in CI's default selection). The
LLM Layer-1 is injected as a stub returning verbatim JSON, so the whole chain
extract-text -> parse -> LOINC map -> normalize -> FHIR -> dedup -> route runs
end-to-end deterministically.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from garmindash.fhir import codesystems as CS
from garmindash.ingest.labs.pipeline import run_pipeline
from garmindash.ingest.labs.verify import ReviewBucket, Status, moves_trend

pytestmark = pytest.mark.integration

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "labs"


def _stub_llm_labcorp(*, system: str, user: str, schema: dict) -> str:
    """Stub Layer-1 LLM: emit verbatim rows for the LabCorp fixture."""
    return json.dumps(
        {
            "report_date": "2026-06-16",
            "lab_name": "LabCorp",
            "analytes": [
                {
                    "analyte_name": "Glucose",
                    "value": 105,
                    "value_text": None,
                    "unit": "mg/dL",
                    "reference_range": {
                        "low": 65,
                        "high": 99,
                        "low_inclusive": True,
                        "high_inclusive": True,
                        "text": None,
                    },
                    "flag": "H",
                    "specimen_date": "2026-06-15",
                    "page": 1,
                },
                {
                    "analyte_name": "Cholesterol, Total",
                    "value": 215,
                    "value_text": None,
                    "unit": "mg/dL",
                    "reference_range": {
                        "low": 100,
                        "high": 199,
                        "low_inclusive": True,
                        "high_inclusive": True,
                        "text": None,
                    },
                    "flag": "H",
                    "specimen_date": "2026-06-15",
                    "page": 1,
                },
                {
                    "analyte_name": "Sodium",
                    "value": 140,
                    "value_text": None,
                    "unit": "mmol/L",
                    "reference_range": {
                        "low": 134,
                        "high": 144,
                        "low_inclusive": True,
                        "high_inclusive": True,
                        "text": None,
                    },
                    "flag": None,
                    "specimen_date": "2026-06-15",
                    "page": 1,
                },
            ],
        }
    )


def test_pipeline_labcorp_end_to_end() -> None:
    text = (_FIXTURES / "labcorp_cmp_lipid.txt").read_text(encoding="utf-8")
    result = run_pipeline(
        text, patient_id="patient-1", model="stub", llm_call=_stub_llm_labcorp
    )

    assert len(result.rows) == 3
    by_name = {r.normalized.analyte_name: r for r in result.rows}

    glucose = by_name["Glucose"]
    assert glucose.loinc is not None
    assert glucose.loinc.loinc_code == "2345-7"
    assert glucose.normalized.ucum_unit == "mg/dL"
    assert glucose.normalized.flag == "H"  # recomputed, matches printed
    # collection date drives the trend axis, not the report date
    assert glucose.effective_time.date().isoformat() == "2026-06-15"

    # FHIR Observation is well-formed and carries the dedup identifier
    obs = glucose.observation
    assert obs is not None
    assert obs["resourceType"] == "Observation"
    assert obs["code"]["coding"][0]["system"] == CS.LOINC
    assert obs["valueQuantity"]["code"] == "mg/dL"
    idents = {i["system"]: i["value"] for i in obs["identifier"]}
    assert "urn:garmindash:lab-observation" in idents
    assert idents["urn:garmindash:lab-observation"] == glucose.ingest_key
    assert len(glucose.ingest_key) == 64

    # high-confidence, all gates pass -> auto-final -> feeds trends
    assert glucose.confidence.bucket is ReviewBucket.AUTO_FINAL
    assert glucose.status is Status.FINAL
    assert moves_trend(glucose.status)


def test_pipeline_dedup_drops_duplicate_rows() -> None:
    def _dup_llm(*, system: str, user: str, schema: dict) -> str:
        one = {
            "analyte_name": "Glucose",
            "value": 105,
            "value_text": None,
            "unit": "mg/dL",
            "reference_range": {
                "low": 65,
                "high": 99,
                "low_inclusive": True,
                "high_inclusive": True,
                "text": None,
            },
            "flag": "H",
            "specimen_date": "2026-06-15",
            "page": 1,
        }
        return json.dumps(
            {"report_date": "2026-06-16", "lab_name": "LabCorp", "analytes": [one, dict(one)]}
        )

    result = run_pipeline("x", patient_id="patient-1", model="stub", llm_call=_dup_llm)
    # identical (patient, loinc, date, value, unit) -> one survives
    assert len(result.rows) == 1


def test_pipeline_quest_out_of_range_value_is_abnormal() -> None:
    # Quest encodes abnormality by column placement (no H/L letter). Here the
    # extracted value sits out of range; Layer-2 must recompute H even with flag=None.
    def _quest_llm(*, system: str, user: str, schema: dict) -> str:
        return json.dumps(
            {
                "report_date": "2026-06-21",
                "lab_name": "Quest Diagnostics",
                "analytes": [
                    {
                        "analyte_name": "Glucose",
                        "value": 125,
                        "value_text": None,
                        "unit": "mg/dL",
                        "reference_range": {
                            "low": 65,
                            "high": 99,
                            "low_inclusive": True,
                            "high_inclusive": True,
                            "text": None,
                        },
                        "flag": None,  # Quest prints no letter flag
                        "specimen_date": "2026-06-20",
                        "page": 1,
                    }
                ],
            }
        )

    result = run_pipeline("x", patient_id="patient-1", model="stub", llm_call=_quest_llm)
    row = result.rows[0]
    assert row.normalized.flag == "H"  # recomputed from value vs range
    assert row.observation is not None
    assert row.observation["interpretation"][0]["coding"][0]["code"] == "H"
