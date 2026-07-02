"""The coverage matrix: MetricKey -> standard-coded MetricDefinition.

One row per :class:`MetricKey`. Both the Garmin pipeline and the lab pipeline
resolve codes through this table, so there is exactly one place that decides how
any metric is represented per the HL7 FHIR R4 + LOINC + UCUM standard.

Coding policy
-------------
* ``is_official=True``  -> ``code_system == LOINC`` with a real LOINC code.
* ``is_official=False`` -> a local CodeSystem code with a ``crosswalk_note``
  explaining the nearest-LOINC rationale / why no LOINC applies.
* Quantitative metrics (Quantity/SampledData) carry a vetted UCUM ``ucum_code``.
* Categorical metrics (CodeableConcept, e.g. training status) carry no unit.

Displays below are our best-known LOINC/UCUM display strings pinned to LOINC
2.81; ``crosswalk_note='display pending LOINC-release verification'`` is *not*
set here — instead CI (test_coverage_matrix + an optional network LOINC check)
verifies codes are well-formed and non-deprecated. See docs/ARCHITECTURE.md §1.5.
"""

from __future__ import annotations

from dataclasses import dataclass

from garmindash.coverage.metric_key import MetricKey as K
from garmindash.fhir import codesystems as CS
from garmindash.fhir.ucum import ucum_display

# FHIR value[x] types
QUANTITY = "Quantity"
SAMPLED = "SampledData"
CODEABLE = "CodeableConcept"

# Observation.category codes
VITAL = "vital-signs"
ACTIVITY = "activity"
LAB = "laboratory"
SURVEY = "survey"


@dataclass(frozen=True)
class MetricDefinition:
    """One coverage-matrix row (mirrors the ``metric_definitions`` DB table)."""

    metric_key: str
    code_system: str
    code: str
    is_official: bool
    display: str
    fhir_value_type: str
    category: str
    ucum_code: str | None = None
    ucum_display: str | None = None
    native_unit: str | None = None
    conversion: dict | None = None
    crosswalk_note: str | None = None
    loinc_version: str = CS.LOINC_VERSION


def _q(
    key: K,
    system: str,
    code: str,
    official: bool,
    display: str,
    ucum: str,
    category: str,
    *,
    native_unit: str | None = None,
    conversion: dict | None = None,
    note: str | None = None,
) -> MetricDefinition:
    """Build a quantitative (Quantity) metric definition."""
    return MetricDefinition(
        metric_key=key.value,
        code_system=system,
        code=code,
        is_official=official,
        display=display,
        fhir_value_type=QUANTITY,
        category=category,
        ucum_code=ucum,
        ucum_display=ucum_display(ucum),
        native_unit=native_unit,
        conversion=conversion,
        crosswalk_note=note,
    )


def _cc(
    key: K,
    system: str,
    code: str,
    official: bool,
    display: str,
    category: str,
    *,
    note: str | None = None,
) -> MetricDefinition:
    """Build a categorical (CodeableConcept) metric definition (no unit)."""
    return MetricDefinition(
        metric_key=key.value,
        code_system=system,
        code=code,
        is_official=official,
        display=display,
        fhir_value_type=CODEABLE,
        category=category,
        crosswalk_note=note,
    )


_LOCAL = "no LOINC code applies to this proprietary Garmin metric; local code minted per §1.5"
_LOCAL_DERIVED = "GarminDash-derived composite; no external code exists"

_DEFS: list[MetricDefinition] = [
    # ---------------- Garmin vitals ----------------
    _q(K.HEART_RATE, CS.LOINC, "8867-4", True, "Heart rate", "/min", VITAL),
    _q(K.RESTING_HEART_RATE, CS.LOINC, "40443-4", True, "Heart rate --resting", "/min", VITAL),
    _q(
        K.MAX_HEART_RATE,
        CS.GARMIN_METRICS,
        "GD-MAXHR",
        False,
        "Heart rate --maximum (device)",
        "/min",
        VITAL,
        note="LOINC lacks a device-observed daily max HR; nearest 8867-4 is instantaneous",
    ),
    _q(K.RESPIRATION_RATE, CS.LOINC, "9279-1", True, "Respiratory rate", "/min", VITAL),
    _q(
        K.SPO2,
        CS.LOINC,
        "59408-5",
        True,
        "Oxygen saturation in Arterial blood by Pulse oximetry",
        "%",
        VITAL,
    ),
    _q(K.BODY_TEMPERATURE, CS.LOINC, "8310-5", True, "Body temperature", "Cel", VITAL),
    _q(K.SKIN_TEMPERATURE, CS.LOINC, "8331-1", True, "Body temperature - Skin", "Cel", VITAL),
    _q(K.BODY_WEIGHT, CS.LOINC, "29463-7", True, "Body weight", "kg", VITAL),
    _q(K.HEIGHT, CS.LOINC, "8302-2", True, "Body height", "cm", VITAL),
    _q(K.BMI, CS.LOINC, "39156-5", True, "Body mass index (BMI)", "kg/m2", VITAL),
    _q(K.BODY_FAT, CS.LOINC, "41982-0", True, "Percentage of body fat Measured", "%", VITAL),
    _q(
        K.MUSCLE_MASS,
        CS.GARMIN_METRICS,
        "GD-MUSCLE-MASS",
        False,
        "Skeletal muscle mass (device)",
        "kg",
        VITAL,
        note="no widely-used LOINC for device bioimpedance muscle mass",
    ),
    _q(K.BP_SYSTOLIC, CS.LOINC, "8480-6", True, "Systolic blood pressure", "mm[Hg]", VITAL),
    _q(K.BP_DIASTOLIC, CS.LOINC, "8462-4", True, "Diastolic blood pressure", "mm[Hg]", VITAL),
    # ---------------- Garmin activity ----------------
    _q(K.STEPS, CS.LOINC, "41950-7", True, "Number of steps in 24 hour Measured", "/d", ACTIVITY),
    _q(
        K.FLOORS,
        CS.GARMIN_METRICS,
        "GD-FLOORS",
        False,
        "Floors climbed in 24 hour",
        "{floors}",
        ACTIVITY,
        note="no LOINC for floors ascended",
    ),
    _q(
        K.DISTANCE,
        CS.GARMIN_METRICS,
        "GD-DISTANCE",
        False,
        "Distance traveled in 24 hour",
        "m",
        ACTIVITY,
        note="no stable LOINC for daily ambulatory distance",
    ),
    _q(
        K.INTENSITY_MIN_MODERATE,
        CS.GARMIN_METRICS,
        "GD-INTENSITY-MIN-MOD",
        False,
        "Moderate intensity minutes",
        "min",
        ACTIVITY,
        note="Garmin proprietary intensity-minutes model",
    ),
    _q(
        K.INTENSITY_MIN_VIGOROUS,
        CS.GARMIN_METRICS,
        "GD-INTENSITY-MIN-VIG",
        False,
        "Vigorous intensity minutes",
        "min",
        ACTIVITY,
        note="Garmin proprietary intensity-minutes model",
    ),
    _q(
        K.CALORIES_ACTIVE,
        CS.GARMIN_METRICS,
        "GD-CALORIES-ACTIVE",
        False,
        "Active energy expenditure",
        "kcal",
        ACTIVITY,
        note="device-estimated; no clinical LOINC",
    ),
    _q(
        K.CALORIES_TOTAL,
        CS.GARMIN_METRICS,
        "GD-CALORIES-TOTAL",
        False,
        "Total energy expenditure",
        "kcal",
        ACTIVITY,
        note="device-estimated; no clinical LOINC",
    ),
    _q(
        K.CALORIES_BMR,
        CS.GARMIN_METRICS,
        "GD-CALORIES-BMR",
        False,
        "Basal metabolic energy expenditure",
        "kcal",
        ACTIVITY,
        note="device-estimated BMR",
    ),
    _q(K.VO2MAX, CS.LOINC, "60842-2", True, "VO2 max", "mL/(kg.min)", VITAL),
    _q(
        K.VO2MAX_CYCLING,
        CS.GARMIN_METRICS,
        "GD-VO2MAX-CYCLING",
        False,
        "VO2 max (cycling, device)",
        "mL/(kg.min)",
        VITAL,
        note="separated from running VO2max 60842-2 to avoid same-day code collision",
    ),
    _q(
        K.FITNESS_AGE,
        CS.GARMIN_METRICS,
        "GD-FITNESS-AGE",
        False,
        "Fitness age (device)",
        "a",
        SURVEY,
        note="Garmin proprietary composite",
    ),
    _q(
        K.HYDRATION_INTAKE,
        CS.GARMIN_METRICS,
        "GD-HYDRATION",
        False,
        "Hydration intake (logged)",
        "g",
        ACTIVITY,
        note=(
            "consumer-logged water intake; nearest LOINC 8999-5 (Fluid intake oral Estimated) "
            "not adopted pending release verification. Garmin reports mL; stored as g "
            "(1 mL water == 1 g) because mL is not yet in the vetted UCUM table"
        ),
    ),
    _q(
        K.TRAINING_EFFECT_AEROBIC,
        CS.GARMIN_METRICS,
        "GD-TE-AEROBIC",
        False,
        "Aerobic training effect (device)",
        "1",
        SURVEY,
        note="Garmin/Firstbeat proprietary 0.0-5.0 scale; daily max across activities",
    ),
    _q(
        K.TRAINING_EFFECT_ANAEROBIC,
        CS.GARMIN_METRICS,
        "GD-TE-ANAEROBIC",
        False,
        "Anaerobic training effect (device)",
        "1",
        SURVEY,
        note="Garmin/Firstbeat proprietary 0.0-5.0 scale; daily max across activities",
    ),
    _q(
        K.ENDURANCE_SCORE,
        CS.GARMIN_METRICS,
        "GD-ENDURANCE-SCORE",
        False,
        "Endurance score (device)",
        "{score}",
        SURVEY,
        note="Garmin proprietary endurance score; no LOINC (design §1.5)",
    ),
    _q(
        K.HILL_SCORE,
        CS.GARMIN_METRICS,
        "GD-HILL-SCORE",
        False,
        "Hill score (device)",
        "{score}",
        SURVEY,
        note="Garmin proprietary hill score; no LOINC (design §1.5)",
    ),
    _q(
        K.LACTATE_THRESHOLD_HR,
        CS.GARMIN_METRICS,
        "GD-LTHR",
        False,
        "Lactate threshold heart rate (device)",
        "/min",
        VITAL,
        note="device-estimated lactate threshold HR; LOINC covers lactate assays, not the HR threshold",
    ),
    # ---------------- Garmin women's health ----------------
    _q(
        K.MENSTRUAL_CYCLE_DAY,
        CS.GARMIN_METRICS,
        "GD-MENSTRUAL-CYCLE-DAY",
        False,
        "Menstrual cycle day",
        "1",
        SURVEY,
        note="day index within the current cycle; LOINC 8665-2 covers only last-period start date",
    ),
    _cc(
        K.MENSTRUAL_PHASE,
        CS.GARMIN_METRICS,
        "GD-MENSTRUAL-PHASE",
        False,
        "Menstrual cycle phase",
        SURVEY,
        note="categorical: menstruation/follicular/ovulation/luteal per Garmin tracking",
    ),
    # ---------------- Garmin sleep ----------------
    _q(K.SLEEP_TOTAL, CS.LOINC, "93832-4", True, "Sleep duration", "s", ACTIVITY),
    _q(K.SLEEP_DEEP, CS.LOINC, "93831-6", True, "Deep sleep duration", "s", ACTIVITY),
    _q(K.SLEEP_LIGHT, CS.LOINC, "93830-8", True, "Light sleep duration", "s", ACTIVITY),
    _q(K.SLEEP_REM, CS.LOINC, "93829-0", True, "REM sleep duration", "s", ACTIVITY),
    _q(
        K.SLEEP_AWAKE,
        CS.SLEEP,
        "sleep-awake",
        False,
        "Awake duration during sleep window",
        "s",
        ACTIVITY,
        note="no confirmed LOINC for intra-sleep awake duration",
    ),
    _q(
        K.SLEEP_EFFICIENCY,
        CS.SLEEP,
        "sleep-efficiency",
        False,
        "Sleep efficiency",
        "%",
        ACTIVITY,
        note="TST/time-in-bed; no stable LOINC",
    ),
    _q(
        K.SLEEP_SCORE,
        CS.GARMIN_METRICS,
        "GD-SLEEPSCORE",
        False,
        "Sleep score (device)",
        "{score}",
        SURVEY,
        note="Garmin proprietary sleep score 0-100",
    ),
    # ---------------- Garmin autonomic / wellness ----------------
    _q(
        K.STRESS,
        CS.GARMIN_METRICS,
        "GD-STRESS",
        False,
        "All-day stress score (device)",
        "{score}",
        SURVEY,
        note="Garmin proprietary HRV-derived stress 0-100",
    ),
    _q(
        K.BODY_BATTERY,
        CS.GARMIN_METRICS,
        "GD-BODYBATTERY",
        False,
        "Body Battery energy (device)",
        "{score}",
        SURVEY,
        note="Garmin/Firstbeat proprietary energy model 0-100",
    ),
    _q(
        K.HRV_RMSSD,
        CS.HRV,
        "rmssd",
        False,
        "Overnight HRV RMSSD",
        "ms",
        VITAL,
        note="LOINC 80404-7 is SDNN, a different statistic; RMSSD has no LOINC",
    ),
    _cc(
        K.HRV_STATUS,
        CS.GARMIN_METRICS,
        "GD-HRV-STATUS",
        False,
        "HRV status (device)",
        VITAL,
        note="categorical: balanced/unbalanced/low/poor",
    ),
    _q(
        K.TRAINING_READINESS,
        CS.GARMIN_METRICS,
        "GD-TRAINING-READINESS",
        False,
        "Training readiness (device)",
        "{score}",
        SURVEY,
        note="Garmin proprietary readiness 0-100",
    ),
    _q(
        K.TRAINING_LOAD,
        CS.GARMIN_METRICS,
        "GD-TRAINING-LOAD",
        False,
        "Acute training load (device)",
        "1",
        SURVEY,
        note="Garmin/Firstbeat EPOC-based load",
    ),
    _cc(
        K.TRAINING_STATUS,
        CS.GARMIN_METRICS,
        "GD-TRAINING-STATUS",
        False,
        "Training status (device)",
        SURVEY,
        note="categorical: productive/maintaining/peaking/overreaching/detraining/...",
    ),
    # ---------------- Derived / composite ----------------
    _q(
        K.DERIVED_READINESS,
        CS.DERIVED_METRICS,
        "readiness-score",
        False,
        "GarminDash readiness composite",
        "{score}",
        SURVEY,
        note=_LOCAL_DERIVED,
    ),
    _q(
        K.DERIVED_TRAINING_LOAD_EWMA,
        CS.DERIVED_METRICS,
        "training-load-ewma",
        False,
        "Training load (EWMA)",
        "1",
        SURVEY,
        note=_LOCAL_DERIVED,
    ),
    _q(
        K.DERIVED_ACWR_RA,
        CS.DERIVED_METRICS,
        "acwr-ra-7-28",
        False,
        "Acute:chronic workload ratio (7:28 rolling avg)",
        "1",
        SURVEY,
        note=_LOCAL_DERIVED,
    ),
    _q(
        K.DERIVED_ACWR_EWMA,
        CS.DERIVED_METRICS,
        "acwr-ewma-7-28",
        False,
        "Acute:chronic workload ratio (7:28 EWMA)",
        "1",
        SURVEY,
        note=_LOCAL_DERIVED,
    ),
    _q(
        K.DERIVED_SLEEP_REGULARITY,
        CS.SLEEP,
        "sleep-regularity-index",
        False,
        "Sleep regularity index",
        "1",
        SURVEY,
        note="Phillips et al. SRI; no LOINC",
    ),
    # ---------------- Blood labs (all LOINC) ----------------
    _q(
        K.LAB_GLUCOSE,
        CS.LOINC,
        "2345-7",
        True,
        "Glucose [Mass/Vol] in Serum or Plasma",
        "mg/dL",
        LAB,
        conversion={"to_ucum": "mmol/L", "factor": 0.0555},
    ),
    _q(
        K.LAB_TOTAL_CHOLESTEROL,
        CS.LOINC,
        "2093-3",
        True,
        "Cholesterol [Mass/Vol] in Serum or Plasma",
        "mg/dL",
        LAB,
        conversion={"to_ucum": "mmol/L", "factor": 0.0259},
    ),
    _q(
        K.LAB_HDL,
        CS.LOINC,
        "2085-9",
        True,
        "HDL Cholesterol [Mass/Vol]",
        "mg/dL",
        LAB,
        conversion={"to_ucum": "mmol/L", "factor": 0.0259},
    ),
    _q(
        K.LAB_LDL,
        CS.LOINC,
        "13457-7",
        True,
        "LDL Cholesterol calculated [Mass/Vol]",
        "mg/dL",
        LAB,
        conversion={"to_ucum": "mmol/L", "factor": 0.0259},
    ),
    _q(
        K.LAB_TRIGLYCERIDES,
        CS.LOINC,
        "2571-8",
        True,
        "Triglyceride [Mass/Vol]",
        "mg/dL",
        LAB,
        conversion={"to_ucum": "mmol/L", "factor": 0.0113},
    ),
    _q(
        K.LAB_CREATININE,
        CS.LOINC,
        "2160-0",
        True,
        "Creatinine [Mass/Vol] in Serum or Plasma",
        "mg/dL",
        LAB,
        conversion={"to_ucum": "umol/L", "factor": 88.42},
    ),
    _q(K.LAB_EGFR, CS.LOINC, "62238-1", True, "eGFR (CKD-EPI)", "mL/min/{1.73_m2}", LAB),
    _q(K.LAB_ALT, CS.LOINC, "1742-6", True, "Alanine aminotransferase [Enzymatic]", "U/L", LAB),
    _q(K.LAB_AST, CS.LOINC, "1920-8", True, "Aspartate aminotransferase [Enzymatic]", "U/L", LAB),
    _q(K.LAB_ALP, CS.LOINC, "6768-6", True, "Alkaline phosphatase [Enzymatic]", "U/L", LAB),
    _q(K.LAB_BILIRUBIN_TOTAL, CS.LOINC, "1975-2", True, "Bilirubin total [Mass/Vol]", "mg/dL", LAB),
    _q(
        K.LAB_ALBUMIN,
        CS.LOINC,
        "1751-7",
        True,
        "Albumin [Mass/Vol] in Serum or Plasma",
        "g/dL",
        LAB,
    ),
    _q(
        K.LAB_TOTAL_PROTEIN,
        CS.LOINC,
        "2885-2",
        True,
        "Protein [Mass/Vol] in Serum or Plasma",
        "g/dL",
        LAB,
    ),
    _q(K.LAB_TSH, CS.LOINC, "3016-3", True, "Thyrotropin [Units/Vol]", "m[IU]/L", LAB),
    _q(K.LAB_FREE_T4, CS.LOINC, "3024-7", True, "Thyroxine (T4) free [Mass/Vol]", "ng/dL", LAB),
    _q(
        K.LAB_FREE_T3,
        CS.LOINC,
        "3051-0",
        True,
        "Triiodothyronine (T3) free [Mass/Vol]",
        "pg/mL",
        LAB,
    ),
    _q(K.LAB_HBA1C, CS.LOINC, "4548-4", True, "Hemoglobin A1c/Hemoglobin.total", "%", LAB),
    _q(K.LAB_FERRITIN, CS.LOINC, "2276-4", True, "Ferritin [Mass/Vol]", "ug/L", LAB),
    _q(K.LAB_IRON, CS.LOINC, "2498-4", True, "Iron [Mass/Vol]", "ug/dL", LAB),
    _q(K.LAB_HEMOGLOBIN, CS.LOINC, "718-7", True, "Hemoglobin [Mass/Vol] in Blood", "g/dL", LAB),
    _q(
        K.LAB_HEMATOCRIT,
        CS.LOINC,
        "4544-3",
        True,
        "Hematocrit [Vol Fraction] by Automated count",
        "%",
        LAB,
    ),
    _q(
        K.LAB_WBC,
        CS.LOINC,
        "6690-2",
        True,
        "Leukocytes [#/Vol] in Blood by Automated count",
        "10*3/uL",
        LAB,
    ),
    _q(
        K.LAB_RBC,
        CS.LOINC,
        "789-8",
        True,
        "Erythrocytes [#/Vol] in Blood by Automated count",
        "10*6/uL",
        LAB,
    ),
    _q(
        K.LAB_PLATELETS,
        CS.LOINC,
        "777-3",
        True,
        "Platelets [#/Vol] in Blood by Automated count",
        "10*3/uL",
        LAB,
    ),
    _q(
        K.LAB_SODIUM,
        CS.LOINC,
        "2951-2",
        True,
        "Sodium [Moles/Vol] in Serum or Plasma",
        "mmol/L",
        LAB,
    ),
    _q(
        K.LAB_POTASSIUM,
        CS.LOINC,
        "2823-3",
        True,
        "Potassium [Moles/Vol] in Serum or Plasma",
        "mmol/L",
        LAB,
    ),
    _q(
        K.LAB_CHLORIDE,
        CS.LOINC,
        "2075-0",
        True,
        "Chloride [Moles/Vol] in Serum or Plasma",
        "mmol/L",
        LAB,
    ),
    _q(K.LAB_CO2, CS.LOINC, "2028-9", True, "Carbon dioxide, total [Moles/Vol]", "mmol/L", LAB),
    _q(
        K.LAB_BUN,
        CS.LOINC,
        "3094-0",
        True,
        "Urea nitrogen [Mass/Vol] in Serum or Plasma",
        "mg/dL",
        LAB,
    ),
    _q(
        K.LAB_CALCIUM,
        CS.LOINC,
        "17861-6",
        True,
        "Calcium [Mass/Vol] in Serum or Plasma",
        "mg/dL",
        LAB,
    ),
    _q(
        K.LAB_MAGNESIUM,
        CS.LOINC,
        "19123-9",
        True,
        "Magnesium [Mass/Vol] in Serum or Plasma",
        "mg/dL",
        LAB,
    ),
    _q(
        K.LAB_URIC_ACID,
        CS.LOINC,
        "3084-1",
        True,
        "Urate [Mass/Vol] in Serum or Plasma",
        "mg/dL",
        LAB,
    ),
    _q(K.LAB_VITAMIN_D, CS.LOINC, "1989-3", True, "25-Hydroxyvitamin D3 [Mass/Vol]", "ng/mL", LAB),
    _q(
        K.LAB_VITAMIN_B12,
        CS.LOINC,
        "2132-9",
        True,
        "Cobalamin (Vitamin B12) [Mass/Vol]",
        "pg/mL",
        LAB,
    ),
    _q(
        K.LAB_FOLATE, CS.LOINC, "2284-8", True, "Folate [Mass/Vol] in Serum or Plasma", "ng/mL", LAB
    ),
    _q(
        K.LAB_HS_CRP,
        CS.LOINC,
        "30522-7",
        True,
        "C reactive protein [Mass/Vol] by High sensitivity method",
        "mg/L",
        LAB,
    ),
    _q(
        K.LAB_INSULIN,
        CS.LOINC,
        "20448-7",
        True,
        "Insulin [Units/Vol] in Serum or Plasma",
        "u[IU]/mL",
        LAB,
    ),
    _q(K.LAB_PSA, CS.LOINC, "2857-1", True, "Prostate specific Ag [Mass/Vol]", "ng/mL", LAB),
]

# The coverage matrix, keyed by metric_key string.
MATRIX: dict[str, MetricDefinition] = {d.metric_key: d for d in _DEFS}


def get(key: K | str) -> MetricDefinition:
    """Resolve a MetricKey (or its string value) to its definition."""
    k = key.value if isinstance(key, K) else key
    return MATRIX[k]
