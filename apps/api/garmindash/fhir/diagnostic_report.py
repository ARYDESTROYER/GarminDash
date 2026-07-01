"""FHIR R4 lab resources + transaction Bundle assembly (ARCHITECTURE §1.4, §7.4).

One lab PDF maps to (per collection event):

* 1 :func:`build_specimen` (SNOMED blood 119297000, ``collectedDateTime``),
* 1 :func:`build_document_reference` (the PDF, ``application/pdf``),
* 1 :func:`build_diagnostic_report` (category v2-0074/LAB, panel LOINC code,
  ``presentedForm``, ``result`` -> leaf Observations),
* N leaf Observations (built by :mod:`garmindash.fhir.observation`).

:func:`assemble_lab_bundle` stitches these into a FHIR **transaction** Bundle
with ``urn:uuid`` fullUrls, so the whole collection event persists atomically.
The trend time axis is always ``Specimen.collection.collectedDateTime`` (the
draw date), never issued/report date.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from garmindash.fhir import codesystems as CS

# SNOMED CT concept for a blood specimen.
_SNOMED_BLOOD = "119297000"
_SNOMED_BLOOD_DISPLAY = "Blood specimen"


def _urn() -> str:
    """A fresh ``urn:uuid:`` fullUrl for an intra-bundle reference."""
    return f"urn:uuid:{uuid.uuid4()}"


def _subject(subject_id: str) -> dict:
    return {"reference": f"Patient/{subject_id}"}


def build_specimen(
    *,
    collected: datetime,
    subject_id: str = "patient-1",
    specimen_id: str | None = None,
    specimen_type: dict | None = None,
    accession: str | None = None,
) -> dict:
    """Build a FHIR ``Specimen`` (blood by default) with a collection datetime."""
    spec: dict = {
        "resourceType": "Specimen",
        "type": specimen_type
        or {
            "coding": [
                {
                    "system": CS.SNOMED,
                    "code": _SNOMED_BLOOD,
                    "display": _SNOMED_BLOOD_DISPLAY,
                }
            ]
        },
        "subject": _subject(subject_id),
        "collection": {"collectedDateTime": collected.isoformat()},
    }
    if specimen_id is not None:
        spec["id"] = specimen_id
    if accession is not None:
        spec["accessionIdentifier"] = {"value": accession}
    return spec


def build_document_reference(
    *,
    subject_id: str = "patient-1",
    content_type: str = "application/pdf",
    url: str | None = None,
    data_b64: str | None = None,
    title: str | None = None,
    doc_id: str | None = None,
    created: datetime | None = None,
) -> dict:
    """Build a ``DocumentReference`` for the source PDF.

    Prefer ``url`` (a Binary/presentedForm reference) over ``data_b64``; if
    ``data_b64`` is supplied it must be raw base64 (no ``data:...;base64,``
    prefix) per ARCHITECTURE §7.4.
    """
    attachment: dict = {"contentType": content_type}
    if url is not None:
        attachment["url"] = url
    if data_b64 is not None:
        attachment["data"] = data_b64
    if title is not None:
        attachment["title"] = title

    doc: dict = {
        "resourceType": "DocumentReference",
        "status": "current",
        "subject": _subject(subject_id),
        "content": [{"attachment": attachment}],
    }
    if doc_id is not None:
        doc["id"] = doc_id
    if created is not None:
        doc["date"] = created.isoformat()
    return doc


def build_diagnostic_report(
    result_ids: list[str],
    *,
    code: dict,
    effective: datetime,
    subject_id: str = "patient-1",
    status: str = "final",
    presented_form: list[dict] | None = None,
    specimen_ref: str | None = None,
    report_id: str | None = None,
    issued: datetime | None = None,
) -> dict:
    """Build a ``DiagnosticReport`` (lab) referencing its leaf Observations.

    ``code`` is the panel ``CodeableConcept`` (panel LOINC where known).
    ``result_ids`` are references to the leaf Observations (``urn:uuid`` or
    ``Observation/<id>``). ``effective`` is the specimen collection datetime —
    the canonical trend axis.
    """
    report: dict = {
        "resourceType": "DiagnosticReport",
        "status": status,
        "category": [
            {
                "coding": [
                    {
                        "system": CS.V2_0074,
                        "code": "LAB",
                        "display": "Laboratory",
                    }
                ]
            }
        ],
        "code": code,
        "subject": _subject(subject_id),
        "effectiveDateTime": effective.isoformat(),
        "result": [{"reference": r} for r in result_ids],
    }
    if report_id is not None:
        report["id"] = report_id
    if issued is not None:
        report["issued"] = issued.isoformat()
    if presented_form is not None:
        report["presentedForm"] = presented_form
    if specimen_ref is not None:
        report["specimen"] = [{"reference": specimen_ref}]
    return report


def _entry(full_url: str, resource: dict, *, method: str = "POST") -> dict:
    """A transaction-Bundle entry with a POST request and urn:uuid fullUrl."""
    resource_type = resource["resourceType"]
    request: dict = {"method": method, "url": resource_type}
    if method == "PUT" and "id" in resource:
        request["url"] = f"{resource_type}/{resource['id']}"
    return {"fullUrl": full_url, "resource": resource, "request": request}


def assemble_lab_bundle(
    *,
    diagnostic_report: dict,
    observations: list[dict],
    specimen: dict | None = None,
    document_reference: dict | None = None,
) -> dict:
    """Assemble a FHIR **transaction** Bundle from the lab resources.

    Rewrites intra-bundle references so the DiagnosticReport points at the
    observations' / specimen's ``urn:uuid`` fullUrls. Every included resource
    becomes one entry; the returned Bundle's ``entry`` count equals
    ``len(observations) + 1 (report) + optional specimen + optional doc-ref``.
    """
    entries: list[dict] = []

    # Assign urn:uuid fullUrls and wire references.
    obs_urns: list[str] = []
    for obs in observations:
        obs_urn = _urn()
        obs_urns.append(obs_urn)
        entries.append(_entry(obs_urn, obs))

    report = dict(diagnostic_report)
    report["result"] = [{"reference": u} for u in obs_urns]

    if specimen is not None:
        spec_urn = _urn()
        entries.append(_entry(spec_urn, specimen))
        report["specimen"] = [{"reference": spec_urn}]

    if document_reference is not None:
        doc_urn = _urn()
        entries.append(_entry(doc_urn, document_reference))
        # presentedForm on the report can point at the document's content.
        report.setdefault("_documentReference", doc_urn)

    report_urn = _urn()
    entries.append(_entry(report_urn, report))

    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": entries,
    }
