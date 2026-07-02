"""Deterministic mock-data generator.

Backs every API router so the FastAPI app is fully runnable with realistic sample
data *before* the DB-backed domains land. Domains will later swap the router
service functions to real repository calls; this module is the seam.

Determinism rules (no ``datetime.now()``/``random`` at import time):
* All series are generated from *date arithmetic* + a hashed per-day seed, so the
  same ``as_of`` date always yields identical output. Callers pass ``as_of``;
  routers default it to :func:`today` (evaluated per-request, never at import).
* Codes/units/displays come from the coverage matrix — never invented here.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from garmindash.coverage.matrix import MATRIX, MetricDefinition
from garmindash.coverage.metric_key import MetricKey as K
from garmindash.ingest.labs.panels import panel_for

# Anchor for deterministic "today" in tests/dev when no explicit date is given.
DEFAULT_AS_OF = date(2026, 7, 2)
HISTORY_DAYS = 90


def today() -> date:
    """Current UTC calendar date (evaluated per call, never at import)."""
    return datetime.now(UTC).date()


def _seed(*parts: str) -> float:
    """Deterministic float in [0, 1) hashed from the given parts."""
    digest = hashlib.sha256("|".join(parts).encode()).digest()
    return int.from_bytes(digest[:8], "big") / float(1 << 64)


def _wave(day_index: int, base: float, amp: float, period: float, phase: float) -> float:
    """Smooth sinusoidal component for realistic-looking trends."""
    return base + amp * math.sin((day_index / period) * 2 * math.pi + phase)


# Per-metric generative parameters: (base, amplitude, period_days, phase, jitter, digits).
_METRIC_PARAMS: dict[K, tuple[float, float, float, float, float, int]] = {
    K.HEART_RATE: (62.0, 4.0, 14.0, 0.0, 3.0, 0),
    K.RESTING_HEART_RATE: (52.0, 3.0, 21.0, 0.5, 2.0, 0),
    K.RESPIRATION_RATE: (14.0, 1.5, 18.0, 1.0, 1.0, 0),
    K.SPO2: (96.0, 1.2, 12.0, 0.3, 1.0, 0),
    K.BODY_TEMPERATURE: (36.6, 0.2, 20.0, 0.0, 0.15, 1),
    K.SKIN_TEMPERATURE: (33.5, 0.5, 22.0, 0.2, 0.3, 1),
    K.BODY_WEIGHT: (74.0, 0.8, 45.0, 0.0, 0.4, 1),
    K.BMI: (23.4, 0.3, 45.0, 0.0, 0.15, 1),
    K.BODY_FAT: (18.0, 1.0, 40.0, 0.5, 0.6, 1),
    K.STEPS: (8200.0, 2600.0, 7.0, 0.0, 1400.0, 0),
    K.FLOORS: (11.0, 5.0, 7.0, 0.3, 3.0, 0),
    K.DISTANCE: (6100.0, 1900.0, 7.0, 0.0, 900.0, 0),
    K.INTENSITY_MIN_MODERATE: (28.0, 14.0, 7.0, 0.2, 8.0, 0),
    K.INTENSITY_MIN_VIGOROUS: (12.0, 8.0, 7.0, 0.6, 5.0, 0),
    K.CALORIES_ACTIVE: (620.0, 220.0, 7.0, 0.0, 120.0, 0),
    K.CALORIES_TOTAL: (2450.0, 260.0, 7.0, 0.0, 140.0, 0),
    K.CALORIES_BMR: (1680.0, 30.0, 45.0, 0.0, 20.0, 0),
    K.VO2MAX: (48.0, 1.2, 60.0, 0.0, 0.4, 0),
    K.SLEEP_TOTAL: (26100.0, 3200.0, 9.0, 0.0, 1600.0, 0),
    K.SLEEP_DEEP: (5400.0, 1200.0, 11.0, 0.4, 700.0, 0),
    K.SLEEP_LIGHT: (14400.0, 1800.0, 8.0, 0.2, 900.0, 0),
    K.SLEEP_REM: (6300.0, 1400.0, 10.0, 0.7, 800.0, 0),
    K.SLEEP_AWAKE: (1500.0, 600.0, 6.0, 0.1, 400.0, 0),
    K.SLEEP_EFFICIENCY: (88.0, 5.0, 9.0, 0.3, 3.0, 0),
    K.SLEEP_SCORE: (78.0, 9.0, 9.0, 0.0, 5.0, 0),
    K.STRESS: (34.0, 10.0, 6.0, 0.5, 6.0, 0),
    K.BODY_BATTERY: (62.0, 16.0, 7.0, 0.0, 8.0, 0),
    K.HRV_RMSSD: (48.0, 8.0, 14.0, 0.0, 5.0, 0),
    K.TRAINING_READINESS: (68.0, 14.0, 7.0, 0.0, 8.0, 0),
    K.TRAINING_LOAD: (420.0, 80.0, 21.0, 0.0, 40.0, 0),
    K.DERIVED_READINESS: (70.0, 12.0, 7.0, 0.0, 7.0, 0),
}

# Metrics surfaced as KPI cards on the Today page, in display order.
_TODAY_METRICS: tuple[K, ...] = (
    K.RESTING_HEART_RATE,
    K.HRV_RMSSD,
    K.STEPS,
    K.SLEEP_TOTAL,
    K.BODY_BATTERY,
    K.STRESS,
    K.VO2MAX,
    K.SPO2,
)


@dataclass(frozen=True)
class Point:
    """One (date, value) sample for a metric."""

    day: date
    value: float


def _round(value: float, digits: int) -> float:
    r = round(value, digits)
    return int(r) if digits == 0 else r


def metric_series(metric_key: K, *, as_of: date, days: int = HISTORY_DAYS) -> list[Point]:
    """Deterministic daily series ending on (and including) ``as_of``."""
    if metric_key not in _METRIC_PARAMS:
        raise KeyError(f"no mock generator for {metric_key.value}")
    base, amp, period, phase, jitter, digits = _METRIC_PARAMS[metric_key]
    start = as_of - timedelta(days=days - 1)
    points: list[Point] = []
    for i in range(days):
        day = start + timedelta(days=i)
        smooth = _wave(i, base, amp, period, phase)
        noise = (_seed(metric_key.value, day.isoformat()) - 0.5) * 2 * jitter
        points.append(Point(day=day, value=_round(max(0.0, smooth + noise), digits)))
    return points


def _latest_two(metric_key: K, as_of: date) -> tuple[Point, Point | None]:
    series = metric_series(metric_key, as_of=as_of, days=8)
    latest = series[-1]
    week_ago = series[0] if len(series) >= 8 else None
    return latest, week_ago


def timeseries_for_loinc(
    loinc: str, *, start: date, end: date, agg: str = "raw"
) -> dict[str, object]:
    """Return the timeseries shape for a LOINC code from mock data.

    Falls back to an empty series (never raises) for unknown codes so the API
    contract holds regardless of input.
    """
    match = next((d for d in MATRIX.values() if d.code == loinc), None)
    unit = match.ucum_code if match and match.ucum_code else ""
    points: list[list[float]] = []
    if match is not None:
        key = next((k for k in K if k.value == match.metric_key), None)
        if key is not None and key in _METRIC_PARAMS:
            span = max(1, (end - start).days + 1)
            for p in metric_series(key, as_of=end, days=span):
                if start <= p.day <= end:
                    epoch_ms = int(
                        datetime.combine(p.day, time(12, 0), tzinfo=UTC).timestamp() * 1000
                    )
                    points.append([epoch_ms, p.value])
    return {"loinc": loinc, "unit": unit or "", "points": points}


def today_metrics(as_of: date | None = None) -> dict[str, object]:
    """Today-page snapshot: KPI cards + readiness sub-object."""
    as_of = as_of or today()
    as_of_dt = datetime.combine(as_of, time(7, 0), tzinfo=UTC).isoformat()
    cards: list[dict[str, object]] = []
    for key in _TODAY_METRICS:
        defn: MetricDefinition = MATRIX[key.value]
        latest, week_ago = _latest_two(key, as_of)
        delta = None if week_ago is None else round(latest.value - week_ago.value, 2)
        cards.append(
            {
                "metric_key": defn.metric_key,
                "loinc": defn.code,
                "display": defn.display,
                "value": latest.value,
                "unit": defn.ucum_code or "",
                "as_of": as_of_dt,
                "delta_7d": delta,
                "is_official": defn.is_official,
            }
        )
    return {"metrics": cards, "readiness": readiness(as_of)}


def readiness(as_of: date | None = None) -> dict[str, object]:
    """Composite readiness gauge + contributions (sleep / HRV / stress)."""
    as_of = as_of or today()
    score = _latest_two(K.DERIVED_READINESS, as_of)[0].value
    sleep_score = _latest_two(K.SLEEP_SCORE, as_of)[0].value
    hrv = _latest_two(K.HRV_RMSSD, as_of)[0].value
    stress = _latest_two(K.STRESS, as_of)[0].value
    baseline = round(_wave(0, 70.0, 4.0, 30.0, 0.0), 0)
    return {
        "score": score,
        "baseline": baseline,
        "delta": round(score - baseline, 1),
        "as_of": as_of.isoformat(),
        "contributions": [
            {"factor": "sleep", "value": sleep_score},
            {"factor": "hrv", "value": hrv},
            {"factor": "stress", "value": stress},
        ],
    }


# --- Labs -----------------------------------------------------------------

# (metric_key, value, ref_low, ref_high, interpretation)
_LAB_PANEL: tuple[tuple[K, float, float, float, str], ...] = (
    (K.LAB_GLUCOSE, 92.0, 70.0, 99.0, "N"),
    (K.LAB_HBA1C, 5.4, 4.0, 5.6, "N"),
    (K.LAB_TOTAL_CHOLESTEROL, 205.0, 125.0, 200.0, "H"),
    (K.LAB_HDL, 58.0, 40.0, 200.0, "N"),
    (K.LAB_LDL, 118.0, 0.0, 100.0, "H"),
    (K.LAB_TRIGLYCERIDES, 96.0, 0.0, 150.0, "N"),
    (K.LAB_CREATININE, 0.95, 0.7, 1.3, "N"),
    (K.LAB_TSH, 2.1, 0.4, 4.0, "N"),
    (K.LAB_FERRITIN, 145.0, 30.0, 400.0, "N"),
    (K.LAB_HEMOGLOBIN, 14.8, 13.5, 17.5, "N"),
    (K.LAB_VITAMIN_D, 28.0, 30.0, 100.0, "L"),
    (K.LAB_HS_CRP, 0.8, 0.0, 3.0, "N"),
)


def lab_results(
    *, panel: str | None = None, status: str | None = None, as_of: date | None = None
) -> dict[str, object]:
    """Lab analytes across two draw events, optionally filtered.

    Row shape mirrors :func:`garmindash.api.transform.labs_response` exactly:
    ``id`` is a deterministic stable string (``mock-<loinc>-<draw date>``, same
    ``as_of`` -> same ids), ``panel`` is the REAL clinical panel slug from
    :func:`~garmindash.ingest.labs.panels.panel_for` (never popped — the panel
    filter and the frontend grouping both key on it).
    """
    as_of = as_of or today()
    draws = [as_of - timedelta(days=7), as_of - timedelta(days=97)]
    results: list[dict[str, object]] = []
    for draw_idx, collected in enumerate(draws):
        collected_at = datetime.combine(collected, time(8, 30), tzinfo=UTC).isoformat()
        for key, value, low, high, interp in _LAB_PANEL:
            defn = MATRIX[key.value]
            # Slight per-draw drift for a realistic trend.
            drift = (_seed(defn.code, collected.isoformat()) - 0.5) * 2 * (value * 0.04)
            v = round(value + (drift if draw_idx else 0.0), 2)
            recomputed = "H" if v > high else "L" if v < low else "N"
            confidence = round(0.90 + _seed(defn.code, "conf", collected.isoformat()) * 0.09, 3)
            verification = "final" if confidence >= 0.95 else "preliminary"
            results.append(
                {
                    "id": f"mock-{defn.code}-{collected.isoformat()}",
                    "analyte_code": defn.code,
                    "display": defn.display,
                    "value": v,
                    "value_text": None,
                    "unit": defn.ucum_code or "",
                    "ref_low": low,
                    "ref_high": high,
                    "ref_text": None,
                    "interpretation": recomputed if draw_idx == 0 else interp,
                    "collected_at": collected_at,
                    "verification_status": verification,
                    "confidence": confidence,
                    "panel": panel_for(key.value),
                }
            )
    if panel:
        results = [r for r in results if r.get("panel") == panel]
    if status:
        results = [r for r in results if r["verification_status"] == status]
    return {"results": results}


# --- Settings: consent + egress ------------------------------------------

_PROVIDERS: tuple[str, ...] = ("ollama", "anthropic", "openai")


def consent() -> list[dict[str, object]]:
    """Provider consent list (cloud default-off, local always on)."""
    return [{"provider": p, "opted_in": p == "ollama"} for p in _PROVIDERS]


def egress_events(as_of: date | None = None) -> dict[str, object]:
    """'What left your device' — a few deterministic egress audit rows."""
    as_of = as_of or today()
    events: list[dict[str, object]] = []
    samples = [
        ("anthropic", "claude-haiku-4-5", "api.anthropic.com", 1240, 380),
        ("anthropic", "claude-opus-4-8", "api.anthropic.com", 2810, 640),
        ("openai", "gpt-4.1-mini", "api.openai.com", 980, 210),
    ]
    for i, (provider, model, host, in_tok, out_tok) in enumerate(samples):
        at = datetime.combine(as_of - timedelta(days=i), time(10, 15), tzinfo=UTC).isoformat()
        events.append(
            {
                "at": at,
                "provider": provider,
                "model": model,
                "host": host,
                "input_tokens": in_tok,
                "output_tokens": out_tok,
            }
        )
    return {"events": events}


# --- Sync state -----------------------------------------------------------


def sync_state(as_of: date | None = None) -> dict[str, object]:
    """Garmin sync watermark / status for the Settings + Today pages."""
    as_of = as_of or today()
    return {
        "source": "connect_api",
        "watermark_date": (as_of - timedelta(days=1)).isoformat(),
        "last_sync_at": datetime.combine(as_of, time(4, 0), tzinfo=UTC).isoformat(),
        "last_sync_status": "ok",
        "circuit_open": False,
        "backoff_until": None,
    }


# --- Chat -----------------------------------------------------------------

CANNED_REPLY = (
    "Here is a grounded summary of your recent data. Your resting heart rate and "
    "overnight HRV are within your personal baseline, and last night's sleep "
    "duration was close to your 7-day average. This is general wellness "
    "information from your own records, not a diagnosis. If you have specific "
    "medical concerns, please consult a clinician."
)


def chat_tokens(reply: str = CANNED_REPLY) -> list[str]:
    """Split a canned reply into SSE-streamable word tokens (deterministic)."""
    words = reply.split(" ")
    return [w if i == 0 else " " + w for i, w in enumerate(words)]
