"""Local FHIR ``CodeSystem`` + ``NamingSystem`` resources (ARCHITECTURE §1.5).

The coverage matrix mints local codes for proprietary Garmin/derived metrics
under four local systems (garmin-metrics, derived-metrics, hrv, sleep). This
module reflects the matrix into self-describing FHIR terminology resources:

* one ``CodeSystem`` per local system, its concepts drawn from every MATRIX row
  that uses that system (code + display + crosswalk note as a designation),
* one ``NamingSystem`` registering all local systems (both the legacy
  ``/fhir/CodeSystem/...`` and the ``/CodeSystem/{domain}`` URL forms).

These make the local codes exportable and audit-friendly without touching the
spine files.
"""

from __future__ import annotations

from garmindash.coverage.matrix import MATRIX, MetricDefinition
from garmindash.fhir import codesystems as CS

# Stable metadata per local system: (url, id, name, title).
_LOCAL_SYSTEM_META: dict[str, tuple[str, str, str]] = {
    CS.GARMIN_METRICS: (
        "garmin-metrics",
        "GarminMetrics",
        "GarminDash Garmin proprietary metrics",
    ),
    CS.DERIVED_METRICS: (
        "derived-metrics",
        "DerivedMetrics",
        "GarminDash derived / composite metrics",
    ),
    CS.HRV: ("hrv", "GarminDashHRV", "GarminDash HRV metrics"),
    CS.SLEEP: ("sleep", "GarminDashSleep", "GarminDash sleep metrics"),
}


def _concept(defn: MetricDefinition) -> dict:
    """One CodeSystem concept from a matrix definition."""
    concept: dict = {"code": defn.code, "display": defn.display}
    if defn.crosswalk_note:
        concept["definition"] = defn.crosswalk_note
    return concept


def _codesystem(system_url: str) -> dict:
    """Build one ``CodeSystem`` resource for a local system URL."""
    cs_id, name, title = _LOCAL_SYSTEM_META[system_url]
    concepts = sorted(
        (_concept(d) for d in MATRIX.values() if d.code_system == system_url),
        key=lambda c: c["code"],
    )
    return {
        "resourceType": "CodeSystem",
        "id": cs_id,
        "url": system_url,
        "version": CS.LOINC_VERSION,
        "name": name,
        "title": title,
        "status": "active",
        "experimental": False,
        "content": "complete",
        "caseSensitive": True,
        "count": len(concepts),
        "concept": concepts,
    }


def local_codesystems() -> list[dict]:
    """Return one FHIR ``CodeSystem`` resource per local system, matrix-derived."""
    return [_codesystem(url) for url in _LOCAL_SYSTEM_META]


def local_naming_system() -> dict:
    """Register every local CodeSystem URL in a single ``NamingSystem``.

    Both the legacy ``/fhir/CodeSystem/...`` and ``/CodeSystem/{domain}`` URL
    forms are registered so either resolves to a known system.
    """
    unique_ids: list[dict] = []
    for url, (_cs_id, name, _title) in _LOCAL_SYSTEM_META.items():
        unique_ids.append(
            {
                "type": "uri",
                "value": url,
                "preferred": True,
                "comment": name,
            }
        )
    return {
        "resourceType": "NamingSystem",
        "id": "garmindash-local-systems",
        "name": "GarminDashLocalCodeSystems",
        "status": "active",
        "kind": "codesystem",
        "date": "2026-07-02",
        "publisher": "GarminDash",
        "responsible": "GarminDash",
        "description": (
            "Registers GarminDash local CodeSystems for proprietary Garmin and "
            "derived metrics that have no LOINC code."
        ),
        "uniqueId": unique_ids,
    }


def all_naming_resources() -> list[dict]:
    """All local terminology resources: every CodeSystem plus the NamingSystem."""
    return [*local_codesystems(), local_naming_system()]
