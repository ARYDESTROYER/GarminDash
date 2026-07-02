"""Clinical panel categorization for lab analytes (PURE).

The coverage matrix carries the FHIR ``Observation.category`` (always
``laboratory`` for labs); the *panel* is the clinical grouping a human thinks
in — lipid panel, CBC, CMP, thyroid… This curated map assigns every ``lab.*``
:class:`~garmindash.coverage.metric_key.MetricKey` to exactly one panel slug,
and a test (``test_labs_panels``) pins the invariant that no lab metric is ever
left uncategorized.

Slugs are shared with the frontend (``components/labs/lib.ts`` PANEL_LABELS);
keep both in sync when adding a panel.
"""

from __future__ import annotations

from garmindash.coverage.metric_key import MetricKey as K

# Panel slug -> human display label (the API returns slugs; labels are for docs
# and any server-rendered surface; the frontend has its own label map).
PANEL_LABELS: dict[str, str] = {
    "lipid": "Lipid Panel",
    "cmp": "Comprehensive Metabolic Panel",
    "cbc": "Complete Blood Count",
    "thyroid": "Thyroid Panel",
    "diabetes": "Diabetes",
    "vitamins": "Vitamins",
    "iron": "Iron Studies",
    "inflammation": "Inflammation",
    "hormones": "Hormones",
    "renal": "Renal",
    "other": "Other",
}

_PANEL_BY_KEY: dict[K, str] = {
    # Lipid panel
    K.LAB_TOTAL_CHOLESTEROL: "lipid",
    K.LAB_HDL: "lipid",
    K.LAB_LDL: "lipid",
    K.LAB_TRIGLYCERIDES: "lipid",
    # Comprehensive metabolic panel (electrolytes, liver, protein)
    K.LAB_GLUCOSE: "cmp",
    K.LAB_SODIUM: "cmp",
    K.LAB_POTASSIUM: "cmp",
    K.LAB_CHLORIDE: "cmp",
    K.LAB_CO2: "cmp",
    K.LAB_CALCIUM: "cmp",
    K.LAB_ALBUMIN: "cmp",
    K.LAB_TOTAL_PROTEIN: "cmp",
    K.LAB_ALP: "cmp",
    K.LAB_ALT: "cmp",
    K.LAB_AST: "cmp",
    K.LAB_BILIRUBIN_TOTAL: "cmp",
    # Renal
    K.LAB_BUN: "renal",
    K.LAB_CREATININE: "renal",
    K.LAB_EGFR: "renal",
    K.LAB_URIC_ACID: "renal",
    # Complete blood count
    K.LAB_HEMOGLOBIN: "cbc",
    K.LAB_HEMATOCRIT: "cbc",
    K.LAB_WBC: "cbc",
    K.LAB_RBC: "cbc",
    K.LAB_PLATELETS: "cbc",
    # Thyroid
    K.LAB_TSH: "thyroid",
    K.LAB_FREE_T4: "thyroid",
    K.LAB_FREE_T3: "thyroid",
    # Diabetes / glycemic control
    K.LAB_HBA1C: "diabetes",
    K.LAB_INSULIN: "diabetes",
    # Vitamins
    K.LAB_VITAMIN_D: "vitamins",
    K.LAB_VITAMIN_B12: "vitamins",
    K.LAB_FOLATE: "vitamins",
    # Iron studies
    K.LAB_FERRITIN: "iron",
    K.LAB_IRON: "iron",
    # Inflammation
    K.LAB_HS_CRP: "inflammation",
    # Hormones / tumor markers
    K.LAB_PSA: "hormones",
    # Other
    K.LAB_MAGNESIUM: "other",
}

# String-keyed view ("lab.glucose" -> "cmp") for callers holding metric_key strs.
PANEL_BY_METRIC_KEY: dict[str, str] = {k.value: v for k, v in _PANEL_BY_KEY.items()}


def panel_for(metric_key: str) -> str | None:
    """Panel slug for a ``lab.*`` metric key; None for non-lab keys."""
    return PANEL_BY_METRIC_KEY.get(metric_key)


__all__ = ["PANEL_BY_METRIC_KEY", "PANEL_LABELS", "panel_for"]
