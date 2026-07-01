"""Analyte-name -> LOINC / MetricKey resolver (ARCHITECTURE §7.3).

Resolution order:

1. **Persistent override map** (PURE, unit-tested): a curated dict of common
   analyte synonyms -> the ``lab.*`` :class:`MetricKey` from the coverage matrix.
   Checked FIRST; deterministic and offline. e.g. "Hemoglobin A1c" / "HbA1c" /
   "A1C" -> ``4548-4``.
2. **rapidfuzz** ``token_set_ratio`` lexical fallback (import-guarded) over the
   matrix display strings + synonyms, when the override map misses.

The embedding index (all-MiniLM-L6-v2 in pgvector) and the NLM Clinical Tables
API are separate egress-gated tiers wired in the pipeline, not here. Auto-accept
still requires unit compatibility + specimen disambiguation downstream; a name
match alone is never sufficient (serum vs plasma vs urine differ only in SYSTEM).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import structlog

from garmindash.coverage.matrix import MATRIX, MetricDefinition
from garmindash.coverage.metric_key import MetricKey as K

log = structlog.get_logger(__name__)


def _norm(name: str) -> str:
    """Normalize an analyte name for lookup: lowercase, collapse non-alnum runs."""
    return re.sub(r"[^a-z0-9]+", " ", name.strip().lower()).strip()


# Curated synonym -> MetricKey overrides. Keys are pre-normalized by _norm at
# build time so lookups are O(1). Only lab.* metrics are targets.
_RAW_OVERRIDES: dict[K, tuple[str, ...]] = {
    K.LAB_GLUCOSE: ("glucose", "glucose fasting", "fasting glucose", "gluc", "blood glucose"),
    K.LAB_TOTAL_CHOLESTEROL: (
        "cholesterol total",
        "total cholesterol",
        "cholesterol",
        "chol total",
    ),
    K.LAB_HDL: (
        "hdl",
        "hdl cholesterol",
        "hdl c",
        "cholesterol hdl",
        "high density lipoprotein",
    ),
    K.LAB_LDL: (
        "ldl",
        "ldl cholesterol",
        "ldl calculated",
        "ldl c calc",
        "ldl cholesterol calc",
        "ldl cholesterol calculated",
        "cholesterol ldl calculated",
    ),
    K.LAB_TRIGLYCERIDES: ("triglycerides", "trig", "trigs", "triglyceride"),
    K.LAB_CREATININE: ("creatinine", "creat", "creatinine serum"),
    K.LAB_EGFR: ("egfr", "estimated gfr", "gfr estimated", "egfr ckd epi", "e gfr"),
    K.LAB_ALT: ("alt", "alt sgpt", "sgpt", "alanine aminotransferase"),
    K.LAB_AST: ("ast", "ast sgot", "sgot", "aspartate aminotransferase"),
    K.LAB_ALP: ("alp", "alkaline phosphatase", "alk phos"),
    K.LAB_BILIRUBIN_TOTAL: ("bilirubin total", "total bilirubin", "bilirubin", "t bili"),
    K.LAB_ALBUMIN: ("albumin", "alb"),
    K.LAB_TOTAL_PROTEIN: ("total protein", "protein total", "protein"),
    K.LAB_TSH: ("tsh", "thyrotropin", "thyroid stimulating hormone"),
    K.LAB_FREE_T4: ("free t4", "ft4", "t4 free", "thyroxine free"),
    K.LAB_FREE_T3: ("free t3", "ft3", "t3 free", "triiodothyronine free"),
    K.LAB_HBA1C: (
        "hemoglobin a1c",
        "hba1c",
        "a1c",
        "hgb a1c",
        "glycohemoglobin",
        "hemoglobin a1c hgb",
    ),
    K.LAB_FERRITIN: ("ferritin",),
    K.LAB_IRON: ("iron", "iron total", "fe"),
    K.LAB_HEMOGLOBIN: ("hemoglobin", "hgb", "hb", "haemoglobin"),
    K.LAB_HEMATOCRIT: ("hematocrit", "hct", "haematocrit"),
    K.LAB_WBC: (
        "wbc",
        "white blood cell count",
        "white blood cells",
        "leukocytes",
        "white cell count",
    ),
    K.LAB_RBC: ("rbc", "red blood cell count", "red blood cells", "erythrocytes"),
    K.LAB_PLATELETS: ("platelets", "platelet count", "plt"),
    K.LAB_SODIUM: ("sodium", "na", "na serum"),
    K.LAB_POTASSIUM: ("potassium", "k", "k serum"),
    K.LAB_CHLORIDE: ("chloride", "cl"),
    K.LAB_CO2: ("co2", "carbon dioxide", "carbon dioxide total", "bicarbonate", "hco3"),
    K.LAB_BUN: ("bun", "urea nitrogen", "blood urea nitrogen"),
    K.LAB_CALCIUM: ("calcium", "ca", "calcium total"),
    K.LAB_MAGNESIUM: ("magnesium", "mg", "magnesium serum"),
    K.LAB_URIC_ACID: ("uric acid", "urate"),
    K.LAB_VITAMIN_D: (
        "vitamin d",
        "vitamin d 25 oh",
        "25 hydroxyvitamin d",
        "25 oh vitamin d",
        "vitamin d 25 hydroxy",
    ),
    K.LAB_VITAMIN_B12: ("vitamin b12", "b12", "cobalamin", "vitamin b 12"),
    K.LAB_FOLATE: ("folate", "folic acid", "folate serum"),
    K.LAB_HS_CRP: (
        "hs crp",
        "high sensitivity crp",
        "c reactive protein high sensitivity",
        "hscrp",
        "crp hs",
    ),
    K.LAB_INSULIN: ("insulin", "insulin fasting", "fasting insulin"),
    K.LAB_PSA: ("psa", "prostate specific antigen", "psa total"),
}

# Flattened normalized-synonym -> MetricKey for O(1) override lookup.
_OVERRIDES: dict[str, K] = {}
for _key, _syns in _RAW_OVERRIDES.items():
    for _s in _syns:
        _OVERRIDES[_norm(_s)] = _key


@dataclass(frozen=True)
class LoincMatch:
    """A resolved LOINC candidate."""

    metric_key: str
    loinc_code: str
    code_system: str
    display: str
    score: float  # 1.0 for an exact override hit; fuzz ratio/100 for fallback
    source: str  # "override" | "rapidfuzz"


def _match_from_key(key: K, score: float, source: str) -> LoincMatch:
    defn: MetricDefinition = MATRIX[key.value]
    return LoincMatch(
        metric_key=defn.metric_key,
        loinc_code=defn.code,
        code_system=defn.code_system,
        display=defn.display,
        score=score,
        source=source,
    )


def resolve_override(analyte_name: str) -> LoincMatch | None:
    """Resolve via the persistent override map only (PURE, offline).

    Returns a :class:`LoincMatch` with ``score=1.0`` on an exact synonym hit,
    else ``None``. This is the first tier and the only one unit-tested here.
    """
    match_key = _OVERRIDES.get(_norm(analyte_name))
    if match_key is None:
        return None
    return _match_from_key(match_key, 1.0, "override")


def resolve(analyte_name: str, *, min_score: float = 0.85) -> LoincMatch | None:
    """Resolve an analyte name to a LOINC candidate (override -> rapidfuzz).

    The override map is checked first (deterministic). On a miss, rapidfuzz
    ``token_set_ratio`` is used as a lexical fallback over the override synonyms;
    rapidfuzz is imported lazily so unit tests exercising the override path never
    import it. Returns ``None`` if the best fuzzy score is below ``min_score``
    (the pipeline then routes to embedding/NLM tiers or human confirmation).
    """
    exact = resolve_override(analyte_name)
    if exact is not None:
        return exact

    try:
        from rapidfuzz import fuzz, process  # type: ignore
    except ImportError:  # pragma: no cover - unit tests don't reach here
        log.debug("rapidfuzz_unavailable", analyte=analyte_name)
        return None

    query = _norm(analyte_name)
    choices = list(_OVERRIDES.keys())
    best = process.extractOne(query, choices, scorer=fuzz.token_set_ratio)
    if best is None:
        return None
    synonym, raw_score, _ = best
    score = raw_score / 100.0
    if score < min_score:
        return None
    return _match_from_key(_OVERRIDES[synonym], score, "rapidfuzz")
