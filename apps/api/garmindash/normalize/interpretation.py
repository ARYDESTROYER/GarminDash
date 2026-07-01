"""Server-side interpretation flags (ARCHITECTURE §6.4).

``interpretation`` is computed at ingest, never trusted from the source:
``value < low -> L``, ``value > high -> H``, else ``N``. ``HH``/``LL``/``AA``
are reserved for explicit critical thresholds and are NOT produced here.

The FHIR ``CodeableConcept`` uses the v3-ObservationInterpretation system.
"""

from __future__ import annotations

from garmindash.fhir import codesystems as CS

# v3-ObservationInterpretation display strings (required-binding subset we emit).
_INTERPRETATION_DISPLAY: dict[str, str] = {
    "N": "Normal",
    "H": "High",
    "L": "Low",
    "A": "Abnormal",
    "HH": "Critical high",
    "LL": "Critical low",
    "AA": "Critical abnormal",
}


def interpret(
    value: float | None,
    low: float | None,
    high: float | None,
) -> str | None:
    """Compute a quantitative interpretation flag.

    Returns ``'L'`` if ``value < low``, ``'H'`` if ``value > high``, ``'N'`` if
    the value sits within (or on the bounds of) a range, or ``None`` when no
    numeric value or no bound is available (cannot assert normality).
    """
    if value is None:
        return None
    if low is None and high is None:
        return None
    if low is not None and value < low:
        return "L"
    if high is not None and value > high:
        return "H"
    return "N"


def to_fhir_interpretation(flag: str | None) -> dict | None:
    """Build an ``Observation.interpretation`` CodeableConcept for a flag.

    Returns ``None`` when ``flag`` is falsy so callers can omit the element.
    """
    if not flag:
        return None
    display = _INTERPRETATION_DISPLAY.get(flag, flag)
    return {
        "coding": [
            {
                "system": CS.INTERPRETATION,
                "code": flag,
                "display": display,
            }
        ]
    }
