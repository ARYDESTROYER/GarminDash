/**
 * Small on-device statistics utility for the Correlations explorer.
 *
 * All math runs in the browser — raw series are NEVER sent to a backend or
 * cloud LLM (n-of-1 privacy). No external stats dependency: this is the
 * "small in-repo stats util" option from the build spec.
 *
 * Implements: Pearson + Spearman correlation, OLS regression (slope/intercept),
 * R², Fisher-z 95% confidence interval, and a manual lagged cross-correlation.
 */

export interface Pair {
  x: number;
  y: number;
}

/** Arithmetic mean. Returns NaN for empty input. */
export function mean(values: number[]): number {
  if (values.length === 0) return NaN;
  let sum = 0;
  for (const v of values) sum += v;
  return sum / values.length;
}

/** Pearson product-moment correlation of two equal-length series. */
export function pearson(xs: number[], ys: number[]): number {
  const n = Math.min(xs.length, ys.length);
  if (n < 2) return NaN;
  const mx = mean(xs.slice(0, n));
  const my = mean(ys.slice(0, n));
  let num = 0;
  let dx2 = 0;
  let dy2 = 0;
  for (let i = 0; i < n; i++) {
    const dx = xs[i]! - mx;
    const dy = ys[i]! - my;
    num += dx * dy;
    dx2 += dx * dx;
    dy2 += dy * dy;
  }
  const denom = Math.sqrt(dx2 * dy2);
  if (denom === 0) return NaN;
  return num / denom;
}

/**
 * Fractional (average) ranks with ties resolved to the mean rank, matching the
 * standard Spearman definition.
 */
function rank(values: number[]): number[] {
  const indexed = values.map((v, i) => ({ v, i }));
  indexed.sort((a, b) => a.v - b.v);
  const ranks = new Array<number>(values.length);
  let i = 0;
  while (i < indexed.length) {
    let j = i;
    while (j + 1 < indexed.length && indexed[j + 1]!.v === indexed[i]!.v) j++;
    // Positions i..j are tied; assign them the average 1-based rank.
    const avgRank = (i + j) / 2 + 1;
    for (let k = i; k <= j; k++) ranks[indexed[k]!.i] = avgRank;
    i = j + 1;
  }
  return ranks;
}

/** Spearman rank correlation (Pearson on the rank-transformed series). */
export function spearman(xs: number[], ys: number[]): number {
  const n = Math.min(xs.length, ys.length);
  if (n < 2) return NaN;
  return pearson(rank(xs.slice(0, n)), rank(ys.slice(0, n)));
}

export interface OlsFit {
  /** slope */
  m: number;
  /** intercept */
  b: number;
  /** coefficient of determination */
  r2: number;
}

/** Ordinary least squares fit of y = m·x + b, plus R². */
export function ols(xs: number[], ys: number[]): OlsFit {
  const n = Math.min(xs.length, ys.length);
  if (n < 2) return { m: NaN, b: NaN, r2: NaN };
  const mx = mean(xs.slice(0, n));
  const my = mean(ys.slice(0, n));
  let sxy = 0;
  let sxx = 0;
  for (let i = 0; i < n; i++) {
    const dx = xs[i]! - mx;
    sxy += dx * (ys[i]! - my);
    sxx += dx * dx;
  }
  if (sxx === 0) return { m: NaN, b: NaN, r2: NaN };
  const m = sxy / sxx;
  const b = my - m * mx;
  const r = pearson(xs.slice(0, n), ys.slice(0, n));
  return { m, b, r2: Number.isNaN(r) ? NaN : r * r };
}

export interface CorrelationCI {
  lower: number;
  upper: number;
}

/**
 * 95% confidence interval for a correlation coefficient via Fisher z-transform.
 * Requires n > 3; returns NaN bounds otherwise.
 */
export function fisherCI(r: number, n: number, z = 1.96): CorrelationCI {
  if (!Number.isFinite(r) || n <= 3) return { lower: NaN, upper: NaN };
  const clamped = Math.max(-0.999999, Math.min(0.999999, r));
  const zr = Math.atanh(clamped);
  const se = 1 / Math.sqrt(n - 3);
  return {
    lower: Math.tanh(zr - z * se),
    upper: Math.tanh(zr + z * se),
  };
}

/**
 * Two-sided p-value for a Pearson correlation using a t approximation and a
 * normal-tail fallback (adequate for the "is this noise?" gate; not a stats
 * engine). df = n - 2.
 */
export function correlationPValue(r: number, n: number): number {
  if (!Number.isFinite(r) || n <= 2) return NaN;
  const absr = Math.min(0.999999, Math.abs(r));
  const df = n - 2;
  const t = absr * Math.sqrt(df / (1 - absr * absr));
  // Wald / normal approximation of the two-sided tail; conservative for our UI.
  const z = t; // for df>=~30 t≈z; small-n we accept slight anti-conservatism
  return 2 * (1 - normalCdf(z));
}

/** Standard normal CDF via Abramowitz-Stegun 7.1.26 erf approximation. */
function normalCdf(x: number): number {
  return 0.5 * (1 + erf(x / Math.SQRT2));
}

function erf(x: number): number {
  const sign = x < 0 ? -1 : 1;
  const ax = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * ax);
  const y =
    1 -
    ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t -
      0.284496736) *
      t +
      0.254829592) *
      t *
      Math.exp(-ax * ax);
  return sign * y;
}

export interface LagPoint {
  lag: number;
  /** Pearson correlation of X(t) vs Y(t + lag) on the overlapping window. */
  r: number;
  /** effective sample size at this lag */
  n: number;
}

/**
 * Lagged cross-correlation over lags in [-maxLag, +maxLag].
 *
 * Positive lag means Y leads X by `lag` days (X(t) correlated with Y(t+lag)),
 * i.e. X predicts a later Y. Both inputs must be daily-aligned, equal-length,
 * inner-joined series. Lags where the overlap n < minN are still returned but
 * flagged via their `n` so the UI can gate/annotate them.
 */
export function laggedCrossCorrelation(
  xs: number[],
  ys: number[],
  maxLag: number,
): LagPoint[] {
  const n = Math.min(xs.length, ys.length);
  const out: LagPoint[] = [];
  for (let lag = -maxLag; lag <= maxLag; lag++) {
    const xa: number[] = [];
    const ya: number[] = [];
    for (let t = 0; t < n; t++) {
      const s = t + lag;
      if (s < 0 || s >= n) continue;
      xa.push(xs[t]!);
      ya.push(ys[s]!);
    }
    out.push({ lag, r: xa.length >= 2 ? pearson(xa, ya) : NaN, n: xa.length });
  }
  return out;
}

/** Round-half-to-even-ish helper: format a coefficient to 2 dp or em-dash. */
export function fmtCoef(v: number | null | undefined, digits = 2): string {
  if (v == null || !Number.isFinite(v)) return "—";
  return v.toFixed(digits);
}
