"""The shared normalizer: one funnel that maps every ingested datum to a
:class:`~garmindash.normalize.normalizer.NormalizedPoint` coded per the
FHIR R4 + LOINC + UCUM standard.

Both the Garmin pipeline and the lab-PDF pipeline MUST go through
:func:`~garmindash.normalize.normalizer.normalize_metric` so that codes,
units, categories and the ``is_official`` flag come from exactly one place
(the coverage matrix).
"""

from __future__ import annotations

from garmindash.normalize.interpretation import interpret, to_fhir_interpretation
from garmindash.normalize.normalizer import NormalizedPoint, normalize_metric
from garmindash.normalize.units import convert, is_convertible

__all__ = [
    "NormalizedPoint",
    "convert",
    "interpret",
    "is_convertible",
    "normalize_metric",
    "to_fhir_interpretation",
]
