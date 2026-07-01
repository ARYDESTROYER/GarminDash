"""Canonical code-system URLs used by the coverage matrix.

Primary standard: LOINC. Units: UCUM. Where no LOINC code exists for a Garmin
proprietary metric, we mint a stable local code in one of the local CodeSystems
below and record a crosswalk note. Every local system is registered in a FHIR
NamingSystem resource (see garmindash/fhir/naming.py) so the codes are
self-describing and exportable.

The two ``/fhir/CodeSystem/...`` URLs are retained verbatim from the original
design to avoid churn; new systems follow the ``/CodeSystem/{domain}`` convention.
"""

from __future__ import annotations

# --- Standard external systems ---------------------------------------------
LOINC = "http://loinc.org"
UCUM = "http://unitsofmeasure.org"
SNOMED = "http://snomed.info/sct"
INTERPRETATION = "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation"
OBSERVATION_CATEGORY = "http://terminology.hl7.org/CodeSystem/observation-category"
V2_0074 = "http://terminology.hl7.org/CodeSystem/v2-0074"

# LOINC release pinned as a config constant. Stored displays are validated
# against this release at build/upgrade time (see docs/ARCHITECTURE.md §1.5).
LOINC_VERSION = "2.81"

# --- Local CodeSystems (permanent, not placeholders) -----------------------
GARMIN_METRICS = "https://garmindash.local/fhir/CodeSystem/garmin-metrics"
DERIVED_METRICS = "https://garmindash.local/fhir/CodeSystem/derived-metrics"
HRV = "https://garmindash.local/CodeSystem/hrv"
SLEEP = "https://garmindash.local/CodeSystem/sleep"

LOCAL_SYSTEMS = frozenset({GARMIN_METRICS, DERIVED_METRICS, HRV, SLEEP})
ALL_SYSTEMS = frozenset({LOINC, *LOCAL_SYSTEMS})


def is_local(system: str) -> bool:
    return system in LOCAL_SYSTEMS


def is_loinc(system: str) -> bool:
    return system == LOINC
