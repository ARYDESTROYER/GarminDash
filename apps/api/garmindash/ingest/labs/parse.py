"""Two-layer LLM parse (ARCHITECTURE §7.2).

* **Layer 1** (``extract_verbatim``) — grammar-constrained LLM emits verbatim
  strings only, validated against :class:`~garmindash.ingest.labs.schema.LabReport`.
  Calls the LLM gateway and is therefore import-guarded (the gateway pulls
  litellm). Nothing here imports it at module top.

* **Layer 2** (``normalize_row`` and friends) — PURE, deterministic Python:
  unit -> UCUM (case-sensitive), unicode-dash reference-range parsing, and flag
  RECOMPUTATION from value vs range. HH/LL are assigned ONLY from an explicit
  critical marker, never derived from the reference interval. On a printed-vs-
  computed flag mismatch the row is marked ``needs_review`` (we trust neither).

Layer 2 is heavily unit-tested and has no heavy imports.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

import structlog

from garmindash.fhir.ucum import is_valid_ucum
from garmindash.ingest.labs.schema import AnalyteRow, ReferenceRange

log = structlog.get_logger(__name__)

# --------------------------------------------------------------------------- #
# UCUM canonicalization — case-sensitive lookup of verbatim printed units.
# Keys are lowercased/space-stripped; values are vetted UCUM codes (fhir.ucum).
# --------------------------------------------------------------------------- #
_UCUM_LOOKUP: dict[str, str] = {
    "mg/dl": "mg/dL",
    "g/dl": "g/dL",
    "ng/dl": "ng/dL",
    "ug/dl": "ug/dL",
    "mcg/dl": "ug/dL",
    "µg/dl": "ug/dL",
    "ng/ml": "ng/mL",
    "pg/ml": "pg/mL",
    "ug/l": "ug/L",
    "mcg/l": "ug/L",
    "µg/l": "ug/L",
    "mg/l": "mg/L",
    "mmol/l": "mmol/L",
    "umol/l": "umol/L",
    "µmol/l": "umol/L",
    "mcmol/l": "umol/L",
    "meq/l": "mmol/L",  # monovalent electrolytes: mEq/L == mmol/L
    "u/l": "U/L",
    "iu/l": "U/L",
    "%": "%",
    "percent": "%",
    "miu/l": "m[IU]/L",
    "muiu/ml": "u[IU]/mL",
    "uiu/ml": "u[IU]/mL",
    "µiu/ml": "u[IU]/mL",
    "10*3/ul": "10*3/uL",
    "10^3/ul": "10*3/uL",
    "10e3/ul": "10*3/uL",
    "k/ul": "10*3/uL",
    "x10*3/ul": "10*3/uL",
    "thousand/ul": "10*3/uL",
    "10*6/ul": "10*6/uL",
    "10^6/ul": "10*6/uL",
    "m/ul": "10*6/uL",
    "million/ul": "10*6/uL",
    "ratio": "1",
    "": "1",
}


def canonical_ucum(raw_unit: str | None) -> str | None:
    """Map a verbatim printed unit string to a vetted UCUM code (PURE).

    Case-insensitive on the *input* (printed units are inconsistently cased) but
    yields the case-SENSITIVE canonical UCUM code. Returns ``None`` for an
    unrecognized unit so the caller can flag it for review (never guess).
    """
    if raw_unit is None:
        return None
    key = re.sub(r"\s+", "", raw_unit.strip().lower())
    return _UCUM_LOOKUP.get(key)


# --------------------------------------------------------------------------- #
# Reference-range parsing — normalize unicode dashes/operators FIRST.
# --------------------------------------------------------------------------- #
# Unicode dash variants -> ASCII hyphen.
_DASH_CHARS = "‐‑‒–—―−－"
_DASH_RE = re.compile(f"[{_DASH_CHARS}]")
_NUM = r"[-+]?\d+(?:\.\d+)?"

_TWO_SIDED_RE = re.compile(rf"^\s*({_NUM})\s*-\s*({_NUM})\s*$")
_LE_RE = re.compile(rf"^\s*(?:<=|≤)\s*({_NUM})\s*$")
_LT_RE = re.compile(rf"^\s*<\s*({_NUM})\s*$")
_GE_RE = re.compile(rf"^\s*(?:>=|≥)\s*({_NUM})\s*$")
_GT_RE = re.compile(rf"^\s*>\s*({_NUM})\s*$")


def _normalize_dashes(text: str) -> str:
    """Replace unicode dash/minus variants and NBSP with ASCII equivalents."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace(" ", " ")
    return _DASH_RE.sub("-", text)


def parse_reference_range(raw: str | None) -> ReferenceRange:
    """Parse a printed reference-range string into a :class:`ReferenceRange`.

    Handles two-sided ``3.5-5.0``, one-sided ``<200`` / ``>40`` / ``<=5.7`` /
    ``>=60``, after normalizing unicode dashes/operators. Categorical or
    conditional ranges that don't parse numerically are preserved verbatim in
    ``text`` (with ``low``/``high`` left ``None``). PURE.
    """
    if raw is None:
        return ReferenceRange()
    original = raw.strip()
    if not original:
        return ReferenceRange()
    norm = _normalize_dashes(original).strip()

    m = _TWO_SIDED_RE.match(norm)
    if m:
        low, high = float(m.group(1)), float(m.group(2))
        return ReferenceRange(low=low, high=high, low_inclusive=True, high_inclusive=True)

    m = _LE_RE.match(norm)
    if m:
        return ReferenceRange(high=float(m.group(1)), high_inclusive=True, text=original)

    m = _LT_RE.match(norm)
    if m:
        return ReferenceRange(high=float(m.group(1)), high_inclusive=False, text=original)

    m = _GE_RE.match(norm)
    if m:
        return ReferenceRange(low=float(m.group(1)), low_inclusive=True, text=original)

    m = _GT_RE.match(norm)
    if m:
        return ReferenceRange(low=float(m.group(1)), low_inclusive=False, text=original)

    # Categorical / conditional / unparseable -> keep verbatim.
    return ReferenceRange(text=original)


# --------------------------------------------------------------------------- #
# Flag recomputation — value vs parsed range. HH/LL only from explicit critical.
# --------------------------------------------------------------------------- #
def compute_flag(value: float | None, ref: ReferenceRange) -> str | None:
    """Deterministically recompute the interpretation flag from value vs range.

    ``value < low`` -> ``L``; ``value > high`` -> ``H``; within bounds -> ``N``.
    Inclusivity is honored (``low_inclusive=False`` means equalling ``low`` is
    ``L``). Returns ``None`` when there is no value or no bound to compare
    against. NEVER returns HH/LL — those come only from an explicit critical
    marker (see :func:`normalize_row`).
    """
    if value is None:
        return None
    low, high = ref.low, ref.high
    if low is None and high is None:
        return None
    if low is not None and (value < low or (value == low and not ref.low_inclusive)):
        return "L"
    if high is not None and (value > high or (value == high and not ref.high_inclusive)):
        return "H"
    return "N"


@dataclass
class NormalizedRow:
    """Layer-2 output for one analyte: canonicalized + reconciled + review-flagged."""

    analyte_name: str
    value: float | None
    value_text: str | None
    ucum_unit: str | None
    raw_unit: str | None
    reference_range: ReferenceRange
    printed_flag: str | None
    computed_flag: str | None
    flag: str | None  # the flag we trust downstream (computed, unless critical)
    needs_review: bool
    review_reasons: list[str] = field(default_factory=list)
    specimen_date: object | None = None
    page: int | None = None


def normalize_row(row: AnalyteRow, *, critical: bool = False) -> NormalizedRow:
    """Deterministically normalize one verbatim :class:`AnalyteRow` (Layer 2, PURE).

    Steps: canonicalize the unit to UCUM (case-sensitive), re-parse the reference
    range from its ``text`` (or keep already-parsed bounds), recompute the flag
    from value vs range, and reconcile against the printed flag. On a printed-vs-
    computed mismatch, or an unresolvable/invalid unit, mark ``needs_review``.
    ``critical=True`` promotes an out-of-range flag to HH/LL — the ONLY way HH/LL
    is ever assigned.
    """
    reasons: list[str] = []

    ucum = canonical_ucum(row.unit)
    if row.unit is not None and row.unit.strip() != "" and ucum is None:
        reasons.append(f"unrecognized_unit:{row.unit!r}")
    elif ucum is not None and not is_valid_ucum(ucum):  # pragma: no cover - guard
        reasons.append(f"invalid_ucum:{ucum!r}")

    # Prefer numeric bounds already present; otherwise re-parse from text.
    ref = row.reference_range
    if ref.low is None and ref.high is None and ref.text:
        ref = parse_reference_range(ref.text)

    computed = compute_flag(row.value, ref)
    printed = row.flag

    flag = computed
    if critical and computed in ("H", "L"):
        flag = "HH" if computed == "H" else "LL"

    needs_review = False
    # Reconcile printed vs computed (ignore critical-derived HH/LL when comparing).
    if printed is not None and computed is not None:
        printed_base = {"HH": "H", "LL": "L", "A": None}.get(printed, printed)
        if printed_base is not None and printed_base != computed:
            needs_review = True
            reasons.append(f"flag_mismatch:printed={printed},computed={computed}")
    if reasons:
        needs_review = True

    return NormalizedRow(
        analyte_name=row.analyte_name,
        value=row.value,
        value_text=row.value_text,
        ucum_unit=ucum,
        raw_unit=row.unit,
        reference_range=ref,
        printed_flag=printed,
        computed_flag=computed,
        flag=flag,
        needs_review=needs_review,
        review_reasons=reasons,
        specimen_date=row.specimen_date,
        page=row.page,
    )


# --------------------------------------------------------------------------- #
# Layer 1 — LLM verbatim extraction (import-guarded; calls the gateway).
# --------------------------------------------------------------------------- #
_VERBATIM_SYSTEM_PROMPT = (
    "You are a lab-report transcription tool. Copy analyte rows VERBATIM from the "
    "provided text into the given JSON schema. Copy units and any printed H/L "
    "flag exactly as shown. Do NOT infer, compute, convert, or assign LOINC codes, "
    "UCUM units, or flags. If a field is absent, use null."
)


def extract_verbatim(text: str, *, model: str, llm_call=None):
    """Layer 1: call the LLM gateway to emit a strict, verbatim :class:`LabReport`.

    Synchronous by design (the upload pipeline is sync): the default path goes
    through :func:`garmindash.llm.gateway.complete_structured`, which drives the
    async ``call_llm`` choke-point (consent/redaction/audit intact) and returns
    the raw JSON string. Import-guarded: the gateway is imported lazily; tests
    may inject ``llm_call`` (a sync stub ``(system, user, schema) -> JSON str``)
    to exercise the pipeline without any network/heavy import. ``stop_reason``
    refusal/max_tokens must be treated as failure by the caller and
    retried/chunked.
    """
    from garmindash.ingest.labs.schema import LabReport, strict_json_schema

    schema = strict_json_schema()
    if llm_call is None:
        from garmindash.llm import gateway  # module ref so tests can stub call_llm

        raw = gateway.complete_structured(
            model=model,
            system=_VERBATIM_SYSTEM_PROMPT,
            user=text,
            response_schema=schema,
        )
    else:
        raw = llm_call(system=_VERBATIM_SYSTEM_PROMPT, user=text, schema=schema)

    return LabReport.model_validate_json(raw)
