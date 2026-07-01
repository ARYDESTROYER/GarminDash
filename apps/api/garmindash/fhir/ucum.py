"""Curated, vetted UCUM unit table for GarminDash.

Every unit string GarminDash emits MUST appear in ``VALID_UCUM``. These codes
were validated against the UCUM specification (https://ucum.org/ucum). The
coverage-matrix test asserts that every quantitative metric's ``ucum_code`` is a
key here, giving a deterministic, OFFLINE "valid UCUM" guarantee. An optional
network test (tests/integration/test_ucum_nlm.py, marked ``network``,
deselected by default) cross-checks these against the NLM UCUM validation
service so the curated table cannot silently drift from the spec.

UCUM traps encoded here (case/character sensitive):
  * ``mm[Hg]`` not ``mmHg``          * ``kg/m2`` not ``kg/m^2``/``kg/m²``
  * ``/min``  not ``bpm``/``beats/min``  * ``10*3/uL`` not ``10^3/uL``/``K/uL``
  * ``mL/(kg.min)`` (``.`` = multiply)   * ``m[IU]/L`` not ``mIU/L``
  * ``Cel``   not ``C``/``°C``        * ``kcal`` not ``[Cal]``
"""

from __future__ import annotations

# UCUM code -> human-readable display string.
VALID_UCUM: dict[str, str] = {
    # dimensionless / counts / scores
    "1": "index",
    "%": "%",
    "{score}": "score",
    "{steps}": "steps",
    "{floors}": "floors",
    "{beats}/min": "bpm",
    # rates / time
    "/min": "/min",
    "/d": "/day",
    "min": "min",
    "s": "s",
    "ms": "ms",
    "h": "h",
    "a": "years",
    # anthropometrics / vitals
    "kg": "kg",
    "g": "g",
    "cm": "cm",
    "m": "m",
    "km": "km",
    "kg/m2": "kg/m²",
    "Cel": "°C",
    "mm[Hg]": "mmHg",
    "kcal": "kcal",
    "mL/(kg.min)": "mL/kg/min",
    # laboratory concentrations
    "mg/dL": "mg/dL",
    "g/dL": "g/dL",
    "ng/dL": "ng/dL",
    "ug/dL": "µg/dL",
    "ng/mL": "ng/mL",
    "pg/mL": "pg/mL",
    "ug/L": "µg/L",
    "mg/L": "mg/L",
    "mmol/L": "mmol/L",
    "umol/L": "µmol/L",
    "U/L": "U/L",
    "m[IU]/L": "mIU/L",
    "u[IU]/mL": "µIU/mL",
    "10*3/uL": "10³/µL",
    "10*6/uL": "10⁶/µL",
    "mL/min/{1.73_m2}": "mL/min/1.73m²",
}


def is_valid_ucum(code: str) -> bool:
    """True if ``code`` is a vetted UCUM string GarminDash may emit."""
    return code in VALID_UCUM


def ucum_display(code: str) -> str:
    """Human display for a vetted UCUM code. Raises KeyError if unvetted."""
    return VALID_UCUM[code]
