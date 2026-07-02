"""Static enumeration of every metric GarminDash can ingest or derive.

This enum is the "left column" of the coverage matrix. Adding an ingester that
can emit a new metric REQUIRES adding a member here AND a MATRIX row, or CI
fails loudly (schema drift surfaces as a failing metric, never as lost data).
"""

from __future__ import annotations

from enum import Enum


class MetricKey(str, Enum):
    # --- Garmin vitals ---
    HEART_RATE = "garmin.heart_rate"
    RESTING_HEART_RATE = "garmin.resting_heart_rate"
    MAX_HEART_RATE = "garmin.max_heart_rate"
    RESPIRATION_RATE = "garmin.respiration_rate"
    SPO2 = "garmin.spo2"
    BODY_TEMPERATURE = "garmin.body_temperature"
    SKIN_TEMPERATURE = "garmin.skin_temperature"
    BODY_WEIGHT = "garmin.body_weight"
    HEIGHT = "garmin.height"
    BMI = "garmin.bmi"
    BODY_FAT = "garmin.body_fat_percent"
    MUSCLE_MASS = "garmin.muscle_mass"
    BP_SYSTOLIC = "garmin.blood_pressure_systolic"
    BP_DIASTOLIC = "garmin.blood_pressure_diastolic"

    # --- Garmin activity ---
    STEPS = "garmin.steps"
    FLOORS = "garmin.floors_climbed"
    DISTANCE = "garmin.distance"
    INTENSITY_MIN_MODERATE = "garmin.intensity_minutes_moderate"
    INTENSITY_MIN_VIGOROUS = "garmin.intensity_minutes_vigorous"
    CALORIES_ACTIVE = "garmin.calories_active"
    CALORIES_TOTAL = "garmin.calories_total"
    CALORIES_BMR = "garmin.calories_bmr"
    VO2MAX = "garmin.vo2max"
    VO2MAX_CYCLING = "garmin.vo2max_cycling"
    FITNESS_AGE = "garmin.fitness_age"
    HYDRATION_INTAKE = "garmin.hydration_intake"
    TRAINING_EFFECT_AEROBIC = "garmin.training_effect_aerobic"
    TRAINING_EFFECT_ANAEROBIC = "garmin.training_effect_anaerobic"
    ENDURANCE_SCORE = "garmin.endurance_score"
    HILL_SCORE = "garmin.hill_score"
    LACTATE_THRESHOLD_HR = "garmin.lactate_threshold_hr"

    # --- Garmin women's health ---
    MENSTRUAL_CYCLE_DAY = "garmin.menstrual_cycle_day"
    MENSTRUAL_PHASE = "garmin.menstrual_phase"

    # --- Garmin sleep ---
    SLEEP_TOTAL = "garmin.sleep_total"
    SLEEP_DEEP = "garmin.sleep_deep"
    SLEEP_LIGHT = "garmin.sleep_light"
    SLEEP_REM = "garmin.sleep_rem"
    SLEEP_AWAKE = "garmin.sleep_awake"
    SLEEP_EFFICIENCY = "garmin.sleep_efficiency"
    SLEEP_SCORE = "garmin.sleep_score"

    # --- Garmin autonomic / wellness (mostly local codes) ---
    STRESS = "garmin.stress"
    BODY_BATTERY = "garmin.body_battery"
    HRV_RMSSD = "garmin.hrv_rmssd"
    HRV_STATUS = "garmin.hrv_status"
    TRAINING_READINESS = "garmin.training_readiness"
    TRAINING_LOAD = "garmin.training_load"
    TRAINING_STATUS = "garmin.training_status"

    # --- Derived / composite (local derived-metrics system) ---
    DERIVED_READINESS = "derived.readiness_score"
    DERIVED_TRAINING_LOAD_EWMA = "derived.training_load_ewma"
    DERIVED_ACWR_RA = "derived.acwr_ra_7_28"
    DERIVED_ACWR_EWMA = "derived.acwr_ewma_7_28"
    DERIVED_SLEEP_REGULARITY = "derived.sleep_regularity_index"

    # --- Blood labs (all LOINC, laboratory category) ---
    LAB_GLUCOSE = "lab.glucose"
    LAB_TOTAL_CHOLESTEROL = "lab.total_cholesterol"
    LAB_HDL = "lab.hdl"
    LAB_LDL = "lab.ldl_calc"
    LAB_TRIGLYCERIDES = "lab.triglycerides"
    LAB_CREATININE = "lab.creatinine"
    LAB_EGFR = "lab.egfr"
    LAB_ALT = "lab.alt"
    LAB_AST = "lab.ast"
    LAB_ALP = "lab.alp"
    LAB_BILIRUBIN_TOTAL = "lab.bilirubin_total"
    LAB_ALBUMIN = "lab.albumin"
    LAB_TOTAL_PROTEIN = "lab.total_protein"
    LAB_TSH = "lab.tsh"
    LAB_FREE_T4 = "lab.free_t4"
    LAB_FREE_T3 = "lab.free_t3"
    LAB_HBA1C = "lab.hba1c"
    LAB_FERRITIN = "lab.ferritin"
    LAB_IRON = "lab.iron"
    LAB_HEMOGLOBIN = "lab.hemoglobin"
    LAB_HEMATOCRIT = "lab.hematocrit"
    LAB_WBC = "lab.wbc"
    LAB_RBC = "lab.rbc"
    LAB_PLATELETS = "lab.platelets"
    LAB_SODIUM = "lab.sodium"
    LAB_POTASSIUM = "lab.potassium"
    LAB_CHLORIDE = "lab.chloride"
    LAB_CO2 = "lab.co2"
    LAB_BUN = "lab.bun"
    LAB_CALCIUM = "lab.calcium"
    LAB_MAGNESIUM = "lab.magnesium"
    LAB_URIC_ACID = "lab.uric_acid"
    LAB_VITAMIN_D = "lab.vitamin_d_25oh"
    LAB_VITAMIN_B12 = "lab.vitamin_b12"
    LAB_FOLATE = "lab.folate"
    LAB_HS_CRP = "lab.hs_crp"
    LAB_INSULIN = "lab.insulin"
    LAB_PSA = "lab.psa"

    def __str__(self) -> str:  # pragma: no cover - convenience
        return self.value
