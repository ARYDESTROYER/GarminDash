"""Readiness composite -> derived Observation input.

We compute our OWN readiness from raw rMSSD + RHR (never Garmin's proprietary
Body Battery / HRV Status), per design/analytics.md:

    readiness = 0.65 * z_lnRMSSD + 0.35 * z_RHR_inverted

where ``z_RHR_inverted = (baseline_mean_RHR - today_RHR) / baseline_SD_RHR`` so
that a *lower* resting heart rate (good) yields a *positive* contribution. The
composite z is clamped to [-3, 3] and mapped linearly to a 0-100 display scale.

A stress contribution is optionally blended in (also inverted: lower stress is
better). Weights are configurable so per-user config can override them.

>=14 days of baseline are required before a readiness score is shown; below that
``ready=False`` and the score is ``None`` ("building baseline").

Pure python only -- no heavy imports at module top.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from garmindash.logging import get_logger

log = get_logger(__name__)

MIN_BASELINE_DAYS = 14
Z_CLAMP = 3.0

# Default contribution weights (must sum to 1.0). Stress is off by default
# because the firm decision blends HRV + inverted RHR; stress can be enabled by
# supplying a non-zero w_stress (weights are renormalized).
DEFAULT_W_HRV = 0.65
DEFAULT_W_RHR = 0.35
DEFAULT_W_STRESS = 0.0


def clamp(value: float, lo: float = -Z_CLAMP, hi: float = Z_CLAMP) -> float:
    """Clamp ``value`` into ``[lo, hi]``."""
    return min(hi, max(lo, value))


def z_to_display(z: float) -> float:
    """Map a [-3, 3]-clamped z-score to a 0-100 display scale (50 = baseline)."""
    z = clamp(z)
    return 50.0 + (z / Z_CLAMP) * 50.0


@dataclass(frozen=True)
class ReadinessWeights:
    """Configurable readiness contribution weights (renormalized to sum 1.0)."""

    w_hrv: float = DEFAULT_W_HRV
    w_rhr: float = DEFAULT_W_RHR
    w_stress: float = DEFAULT_W_STRESS

    def normalized(self) -> tuple[float, float, float]:
        total = self.w_hrv + self.w_rhr + self.w_stress
        if total <= 0:
            raise ValueError("readiness weights must sum to a positive value")
        return self.w_hrv / total, self.w_rhr / total, self.w_stress / total


@dataclass(frozen=True)
class ReadinessResult:
    """A readiness composite ready to become a derived Observation (0-100).

    ``score`` is the 0-100 display value (``None`` while baseline is building).
    ``composite_z`` is the clamped weighted z. ``contributions`` breaks the score
    down by input for UI + LLM baseline-relative context.
    """

    score: float | None
    composite_z: float | None
    z_hrv: float | None
    z_rhr_inverted: float | None
    z_stress_inverted: float | None
    contributions: dict[str, float] = field(default_factory=dict)
    ready: bool = False


def _z(value: float, mean: float, sd: float) -> float | None:
    if sd <= 0:
        return None
    return (value - mean) / sd


def compute_readiness(
    *,
    ln_rmssd_today: float,
    ln_rmssd_baseline_mean: float,
    ln_rmssd_baseline_sd: float,
    rhr_today: float,
    rhr_baseline_mean: float,
    rhr_baseline_sd: float,
    n_baseline_days: int,
    stress_today: float | None = None,
    stress_baseline_mean: float | None = None,
    stress_baseline_sd: float | None = None,
    weights: ReadinessWeights | None = None,
    min_baseline_days: int = MIN_BASELINE_DAYS,
) -> ReadinessResult:
    """Compute the readiness composite from baseline-relative inputs.

    HRV is in ln(rMSSD) units. RHR and stress are inverted so that lower =
    better contributes positively. Returns an unready result (``score=None``)
    until ``min_baseline_days`` of baseline history exist.
    """
    weights = weights or ReadinessWeights()
    w_hrv, w_rhr, w_stress = weights.normalized()

    z_hrv = _z(ln_rmssd_today, ln_rmssd_baseline_mean, ln_rmssd_baseline_sd)
    # Inverted: lower RHR than baseline -> positive z.
    z_rhr_inv = (
        (rhr_baseline_mean - rhr_today) / rhr_baseline_sd
        if rhr_baseline_sd > 0
        else None
    )

    z_stress_inv: float | None = None
    if (
        w_stress > 0
        and stress_today is not None
        and stress_baseline_mean is not None
        and stress_baseline_sd is not None
        and stress_baseline_sd > 0
    ):
        z_stress_inv = (stress_baseline_mean - stress_today) / stress_baseline_sd

    if n_baseline_days < min_baseline_days:
        log.debug("readiness.building_baseline", n=n_baseline_days)
        return ReadinessResult(
            score=None,
            composite_z=None,
            z_hrv=z_hrv,
            z_rhr_inverted=z_rhr_inv,
            z_stress_inverted=z_stress_inv,
            contributions={},
            ready=False,
        )

    # Renormalize weights across only the inputs we actually have.
    terms: list[tuple[str, float, float]] = []
    if z_hrv is not None:
        terms.append(("hrv", w_hrv, clamp(z_hrv)))
    if z_rhr_inv is not None:
        terms.append(("rhr", w_rhr, clamp(z_rhr_inv)))
    if z_stress_inv is not None:
        terms.append(("stress", w_stress, clamp(z_stress_inv)))

    weight_sum = sum(w for _, w, _ in terms)
    if not terms or weight_sum <= 0:
        return ReadinessResult(
            score=None,
            composite_z=None,
            z_hrv=z_hrv,
            z_rhr_inverted=z_rhr_inv,
            z_stress_inverted=z_stress_inv,
            contributions={},
            ready=False,
        )

    contributions: dict[str, float] = {}
    composite = 0.0
    for name, w, z in terms:
        eff_w = w / weight_sum
        contrib = eff_w * z
        contributions[name] = contrib
        composite += contrib

    composite_z = clamp(composite)
    score = z_to_display(composite_z)
    return ReadinessResult(
        score=score,
        composite_z=composite_z,
        z_hrv=z_hrv,
        z_rhr_inverted=z_rhr_inv,
        z_stress_inverted=z_stress_inv,
        contributions=contributions,
        ready=True,
    )
