"""FHIR R4 ``Observation`` builders (ARCHITECTURE §1.3, §1.4, §6).

Every Observation emitted here targets US Core v9.0.0 shapes:

* ``status='final'`` and an explicit ``category`` (observation-category system),
* ``code.coding`` = LOINC (or a local CodeSystem) with system/code/display,
* ``subject`` -> the single Patient,
* ``effectiveDateTime`` (day-precision or better) — never omitted (vs-1),
* ``valueQuantity`` carrying BOTH ``.code`` (UCUM) and ``.unit`` + ``system``,
* deterministic ``id = sha1('garmin|'+subject+'|'+code+'|'+isoInstant)``.

Blood pressure is ONE Observation (85354-9) with two components and NO
top-level ``value[x]`` (obs-7), built by :func:`build_bp_observation`.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime

from garmindash.coverage.matrix import MetricDefinition
from garmindash.fhir import codesystems as CS
from garmindash.fhir.ucum import ucum_display

# observation-category codes used by US Core (system = observation-category).
_CATEGORY_DISPLAY: dict[str, str] = {
    "vital-signs": "Vital Signs",
    "activity": "Activity",
    "laboratory": "Laboratory",
    "survey": "Survey",
}


def deterministic_id(*, subject_id: str, code: str, iso_instant: str) -> str:
    """Deterministic Observation id = ``sha1('garmin|'+subject+'|'+code+'|'+iso)``."""
    raw = f"garmin|{subject_id}|{code}|{iso_instant}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()  # noqa: S324 (id, not security)


def _iso(effective_time: datetime) -> str:
    """ISO-8601 instant used both for ``effectiveDateTime`` and the id seed."""
    return effective_time.isoformat()


def _category(category: str) -> dict:
    return {
        "coding": [
            {
                "system": CS.OBSERVATION_CATEGORY,
                "code": category,
                "display": _CATEGORY_DISPLAY.get(category, category),
            }
        ]
    }


def _subject(subject_id: str) -> dict:
    return {"reference": f"Patient/{subject_id}"}


def _quantity(value: float, ucum_code: str, ucum_disp: str | None = None) -> dict:
    return {
        "value": value,
        "unit": ucum_disp if ucum_disp is not None else ucum_display(ucum_code),
        "system": CS.UCUM,
        "code": ucum_code,
    }


def _simple_quantity(value: float, ucum_code: str) -> dict:
    return {"value": value, "unit": ucum_display(ucum_code), "system": CS.UCUM, "code": ucum_code}


def build_observation(
    defn: MetricDefinition,
    *,
    value: float | None = None,
    value_text: str | None = None,
    effective_time: datetime,
    effective_date: date,
    subject_id: str = "patient-1",
    device: dict | None = None,
    interpretation: dict | None = None,
    reference_low: float | None = None,
    reference_high: float | None = None,
    group_id: str | None = None,
) -> dict:
    """Build a valid FHIR R4 ``Observation`` from a coverage-matrix definition.

    ``value`` populates ``valueQuantity`` (with UCUM code+unit+system) for
    quantitative metrics; ``value_text`` populates ``valueString`` for
    categorical ones. ``interpretation`` (a CodeableConcept dict), reference
    range (``reference_low``/``reference_high`` SimpleQuantity bounds) and a
    ``device`` reference are attached when provided.

    ``effective_date`` is carried in an extension so the source-local bucketing
    date survives round-trips even though ``effectiveDateTime`` is the UTC
    instant.
    """
    iso = _iso(effective_time)
    obs: dict = {
        "resourceType": "Observation",
        "id": deterministic_id(subject_id=subject_id, code=defn.code, iso_instant=iso),
        "status": "final",
        "category": [_category(defn.category)],
        "code": {
            "coding": [
                {
                    "system": defn.code_system,
                    "code": defn.code,
                    "display": defn.display,
                }
            ],
            "text": defn.display,
        },
        "subject": _subject(subject_id),
        "effectiveDateTime": iso,
    }

    # carry the source-local calendar date used for bucketing.
    obs["_effectiveDateTime"] = {
        "extension": [
            {
                "url": "https://garmindash.local/StructureDefinition/effective-date",
                "valueDate": effective_date.isoformat(),
            }
        ]
    }

    if value is not None and defn.ucum_code is not None:
        obs["valueQuantity"] = _quantity(value, defn.ucum_code, defn.ucum_display)
    elif value_text is not None:
        obs["valueString"] = value_text

    if device is not None:
        obs["device"] = device

    if interpretation is not None:
        obs["interpretation"] = [interpretation]

    ref_range = _reference_range(reference_low, reference_high, defn.ucum_code)
    if ref_range is not None:
        obs["referenceRange"] = [ref_range]

    if group_id is not None:
        obs["_groupId"] = group_id

    if defn.code_system == CS.HRV:
        # HRV RMSSD carries Firstbeat-algorithm provenance (never SDNN).
        obs["method"] = {"text": "rMSSD"}

    return obs


def _reference_range(
    low: float | None,
    high: float | None,
    ucum_code: str | None,
) -> dict | None:
    """Build a ``referenceRange`` with low/high SimpleQuantity bounds (obs-3)."""
    if low is None and high is None:
        return None
    rr: dict = {}
    if low is not None and ucum_code is not None:
        rr["low"] = _simple_quantity(low, ucum_code)
    if high is not None and ucum_code is not None:
        rr["high"] = _simple_quantity(high, ucum_code)
    return rr or None


def build_bp_observation(
    systolic: float,
    diastolic: float,
    *,
    effective_time: datetime,
    effective_date: date,
    subject_id: str = "patient-1",
    device: dict | None = None,
    interpretation: dict | None = None,
    group_id: str | None = None,
) -> dict:
    """Build ONE blood-pressure Observation (85354-9) with two components.

    Systolic (8480-6) and diastolic (8462-4) are components; there is NO
    top-level ``value[x]`` (satisfies obs-7). Both components carry UCUM
    ``mm[Hg]``.
    """
    iso = _iso(effective_time)
    panel_code = "85354-9"
    obs: dict = {
        "resourceType": "Observation",
        "id": deterministic_id(subject_id=subject_id, code=panel_code, iso_instant=iso),
        "status": "final",
        "category": [_category("vital-signs")],
        "code": {
            "coding": [
                {
                    "system": CS.LOINC,
                    "code": panel_code,
                    "display": "Blood pressure panel with all children optional",
                }
            ],
            "text": "Blood pressure",
        },
        "subject": _subject(subject_id),
        "effectiveDateTime": iso,
        "_effectiveDateTime": {
            "extension": [
                {
                    "url": "https://garmindash.local/StructureDefinition/effective-date",
                    "valueDate": effective_date.isoformat(),
                }
            ]
        },
        "component": [
            {
                "code": {
                    "coding": [
                        {
                            "system": CS.LOINC,
                            "code": "8480-6",
                            "display": "Systolic blood pressure",
                        }
                    ]
                },
                "valueQuantity": _quantity(systolic, "mm[Hg]"),
            },
            {
                "code": {
                    "coding": [
                        {
                            "system": CS.LOINC,
                            "code": "8462-4",
                            "display": "Diastolic blood pressure",
                        }
                    ]
                },
                "valueQuantity": _quantity(diastolic, "mm[Hg]"),
            },
        ],
    }

    if device is not None:
        obs["device"] = device
    if interpretation is not None:
        obs["interpretation"] = [interpretation]
    if group_id is not None:
        obs["_groupId"] = group_id

    return obs
