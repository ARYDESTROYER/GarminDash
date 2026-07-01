/**
 * Deterministic, realistic mock dataset for GarminDash.
 *
 * The whole app must render without a backend (NEXT_PUBLIC_API_MOCK !== '0').
 * Everything here is derived from a fixed seed + index — NO Math.random at module
 * scope — so `next build` and Playwright are reproducible run-to-run.
 *
 * Shapes conform to lib/types.ts (the API contract in BUILD_CONTRACT.md).
 */

import type {
  ConsentEntry,
  EgressEvent,
  LabResult,
  ModelAlias,
  Readiness,
  SyncState,
  TimeseriesResponse,
  TodayMetric,
  TodayResponse,
} from "@/lib/types";

// ---------------------------------------------------------------------------
// Deterministic pseudo-random helpers (seedable, pure).
// ---------------------------------------------------------------------------

/** Mulberry32 — small deterministic PRNG. Same seed => same stream. */
function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Deterministic value in [0,1) from a seed and an index (order-independent). */
function hash01(seed: number, index: number): number {
  return mulberry32(seed + index * 2654435761)();
}

/** Deterministic gaussian-ish noise in [-1,1] via two hashed samples. */
function noise(seed: number, index: number): number {
  return (hash01(seed, index) + hash01(seed + 7, index) - 1) as number;
}

// ---------------------------------------------------------------------------
// Time anchoring.
// ---------------------------------------------------------------------------

export const DAYS = 90;
const MS_PER_DAY = 86_400_000;

/**
 * Fixed "now" so builds are reproducible. Anchored to the contract date.
 * The dataset spans the 90 days ending at this instant.
 */
export const MOCK_NOW = Date.UTC(2026, 6, 2, 8, 0, 0); // 2026-07-02T08:00:00Z

/** Midnight UTC of day `i` (0 = oldest, DAYS-1 = today). */
function dayStart(i: number): number {
  const todayMidnight = Math.floor(MOCK_NOW / MS_PER_DAY) * MS_PER_DAY;
  return todayMidnight - (DAYS - 1 - i) * MS_PER_DAY;
}

function isoDate(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

// ---------------------------------------------------------------------------
// Metric generators — each derives a smooth-ish seasonal signal + noise.
// ---------------------------------------------------------------------------

interface MetricSpec {
  key: string;
  loinc: string;
  display: string;
  unit: string;
  isOfficial: boolean;
  seed: number;
  /** value(dayIndex) -> number */
  value: (i: number) => number;
  fractionDigits?: number;
}

const TAU = Math.PI * 2;

const METRIC_SPECS: MetricSpec[] = [
  {
    key: "garmin.heart_rate",
    loinc: "8867-4",
    display: "Heart Rate",
    unit: "/min",
    isOfficial: true,
    seed: 101,
    value: (i) => 62 + 6 * Math.sin((i / 14) * TAU) + noise(101, i) * 4,
  },
  {
    key: "garmin.resting_hr",
    loinc: "40443-4",
    display: "Resting HR",
    unit: "/min",
    isOfficial: true,
    seed: 102,
    value: (i) => 52 + 3 * Math.sin((i / 21) * TAU) + noise(102, i) * 2.5,
  },
  {
    key: "garmin.hrv_rmssd",
    loinc: "GD-HRV-RMSSD",
    display: "HRV (rMSSD)",
    unit: "ms",
    isOfficial: false,
    seed: 103,
    value: (i) => 48 + 10 * Math.sin((i / 18) * TAU + 1) + noise(103, i) * 6,
  },
  {
    key: "garmin.steps",
    loinc: "41950-7",
    display: "Steps",
    unit: "{steps}",
    isOfficial: true,
    seed: 104,
    value: (i) =>
      Math.max(
        0,
        8500 + 3200 * Math.sin((i / 7) * TAU) + noise(104, i) * 2500,
      ),
  },
  {
    key: "garmin.body_battery",
    loinc: "GD-BODYBATTERY",
    display: "Body Battery",
    unit: "{score}",
    isOfficial: false,
    seed: 105,
    value: (i) =>
      Math.min(100, Math.max(5, 62 + 18 * Math.sin((i / 9) * TAU) + noise(105, i) * 10)),
  },
  {
    key: "garmin.stress",
    loinc: "GD-STRESS",
    display: "Stress",
    unit: "{score}",
    isOfficial: false,
    seed: 106,
    value: (i) =>
      Math.min(100, Math.max(2, 34 + 12 * Math.sin((i / 11) * TAU + 2) + noise(106, i) * 8)),
  },
  {
    key: "garmin.spo2",
    loinc: "59408-5",
    display: "SpO₂",
    unit: "%",
    isOfficial: true,
    seed: 107,
    fractionDigits: 0,
    value: (i) => Math.min(100, 96 + noise(107, i) * 1.5),
  },
  {
    key: "garmin.respiration",
    loinc: "9279-1",
    display: "Respiration",
    unit: "/min",
    isOfficial: true,
    seed: 108,
    value: (i) => 14 + 1.5 * Math.sin((i / 16) * TAU) + noise(108, i),
  },
  {
    key: "garmin.vo2max",
    loinc: "60842-2",
    display: "VO₂max",
    unit: "mL/kg/min",
    isOfficial: true,
    seed: 109,
    fractionDigits: 0,
    value: (i) => 48 + i * 0.02 + noise(109, i) * 0.5,
  },
  {
    key: "derived.readiness",
    loinc: "GD-READINESS",
    display: "Readiness",
    unit: "{score}",
    isOfficial: false,
    seed: 110,
    fractionDigits: 0,
    value: (i) =>
      Math.min(100, Math.max(10, 70 + 15 * Math.sin((i / 13) * TAU + 0.5) + noise(110, i) * 9)),
  },
];

const SPEC_BY_LOINC = new Map(METRIC_SPECS.map((s) => [s.loinc, s]));

/** Build a columnar timeseries for one LOINC over the 90-day window. */
export function buildTimeseries(loinc: string): TimeseriesResponse {
  const spec = SPEC_BY_LOINC.get(loinc) ?? METRIC_SPECS[0]!;
  const points: Array<[number, number]> = [];
  for (let i = 0; i < DAYS; i++) {
    const ms = dayStart(i) + 12 * 3_600_000; // noon-ish sample
    const raw = spec.value(i);
    const v =
      spec.fractionDigits != null
        ? Number(raw.toFixed(spec.fractionDigits))
        : Number(raw.toFixed(2));
    points.push([ms, v]);
  }
  return { loinc: spec.loinc, unit: spec.unit, points };
}

// ---------------------------------------------------------------------------
// Today snapshot.
// ---------------------------------------------------------------------------

function latest(spec: MetricSpec): number {
  const raw = spec.value(DAYS - 1);
  return spec.fractionDigits != null
    ? Number(raw.toFixed(spec.fractionDigits))
    : Number(raw.toFixed(1));
}

function delta7d(spec: MetricSpec): number {
  const now = spec.value(DAYS - 1);
  const prior = spec.value(DAYS - 8);
  return Number((now - prior).toFixed(1));
}

export function buildReadiness(): Readiness {
  const spec = SPEC_BY_LOINC.get("GD-READINESS")!;
  const score = Math.round(latest(spec));
  const baseline = 72;
  const delta = score - baseline;
  const level =
    score >= 75 ? "normal" : score >= 55 ? "warning" : score >= 35 ? "warning" : "critical";
  return {
    score,
    baseline,
    delta,
    as_of: new Date(MOCK_NOW).toISOString(),
    level,
    contributions: [
      { key: "sleep", label: "Sleep", value: 78, weight: 0.4 },
      { key: "hrv", label: "HRV", value: 64, weight: 0.35 },
      { key: "stress", label: "Stress recovery", value: 71, weight: 0.25 },
    ],
  };
}

export function buildToday(): TodayResponse {
  const metrics: TodayMetric[] = METRIC_SPECS.filter(
    (s) => s.key !== "derived.readiness",
  ).map((spec) => ({
    metric_key: spec.key,
    loinc: spec.loinc,
    display: spec.display,
    value: latest(spec),
    unit: spec.unit,
    as_of: new Date(MOCK_NOW).toISOString(),
    delta_7d: delta7d(spec),
    is_official: spec.isOfficial,
  }));

  return { metrics, readiness: buildReadiness() };
}

// ---------------------------------------------------------------------------
// Sleep stages (last night, seconds per stage).
// ---------------------------------------------------------------------------

export interface SleepStageBreakdown {
  date: string;
  awake: number;
  rem: number;
  light: number;
  deep: number;
  total: number;
  efficiency: number;
}

export function buildSleep(): SleepStageBreakdown[] {
  const out: SleepStageBreakdown[] = [];
  for (let i = DAYS - 14; i < DAYS; i++) {
    const r = mulberry32(200 + i);
    const deep = Math.round((60 + r() * 40) * 60);
    const rem = Math.round((80 + r() * 40) * 60);
    const light = Math.round((220 + r() * 60) * 60);
    const awake = Math.round((10 + r() * 25) * 60);
    const total = deep + rem + light;
    out.push({
      date: isoDate(dayStart(i)),
      awake,
      rem,
      light,
      deep,
      total,
      efficiency: Number(((total / (total + awake)) * 100).toFixed(1)),
    });
  }
  return out;
}

// ---------------------------------------------------------------------------
// Lab panels (CBC / CMP / lipid / HbA1c / Vit D) with reference ranges.
// Includes one out-of-range analyte and one preliminary (unverified) row.
// ---------------------------------------------------------------------------

interface LabSeed {
  code: string;
  display: string;
  panel: string;
  unit: string;
  value: number;
  low: number | null;
  high: number | null;
  refText?: string;
  status?: LabResult["verification_status"];
  confidence?: number;
  daysAgo?: number;
}

const LAB_SEEDS: LabSeed[] = [
  // Lipid panel
  { code: "2093-3", display: "Total Cholesterol", panel: "lipid", unit: "mg/dL", value: 182, low: null, high: 200 },
  { code: "2085-9", display: "HDL Cholesterol", panel: "lipid", unit: "mg/dL", value: 58, low: 40, high: null },
  { code: "13457-7", display: "LDL (calc)", panel: "lipid", unit: "mg/dL", value: 112, low: null, high: 100, refText: "<100" },
  { code: "2571-8", display: "Triglycerides", panel: "lipid", unit: "mg/dL", value: 96, low: null, high: 150 },
  // HbA1c
  { code: "4548-4", display: "Hemoglobin A1c", panel: "hba1c", unit: "%", value: 5.4, low: null, high: 5.7 },
  // CBC
  { code: "718-7", display: "Hemoglobin", panel: "cbc", unit: "g/dL", value: 15.1, low: 13.5, high: 17.5 },
  { code: "789-8", display: "RBC", panel: "cbc", unit: "10*6/uL", value: 5.1, low: 4.5, high: 5.9 },
  { code: "6690-2", display: "WBC", panel: "cbc", unit: "10*3/uL", value: 6.4, low: 4.0, high: 11.0 },
  { code: "777-3", display: "Platelets", panel: "cbc", unit: "10*3/uL", value: 245, low: 150, high: 400 },
  // CMP
  { code: "2345-7", display: "Glucose", panel: "cmp", unit: "mg/dL", value: 92, low: 70, high: 99 },
  { code: "2160-0", display: "Creatinine", panel: "cmp", unit: "mg/dL", value: 0.98, low: 0.7, high: 1.3 },
  { code: "1742-6", display: "ALT", panel: "cmp", unit: "U/L", value: 22, low: 7, high: 55 },
  { code: "62238-1", display: "eGFR", panel: "cmp", unit: "mL/min/{1.73_m2}", value: 96, low: 90, high: null },
  // Vitamin D — OUT OF RANGE (low), and PRELIMINARY (unverified)
  {
    code: "1989-3",
    display: "Vitamin D, 25-OH",
    panel: "vitamin-d",
    unit: "ng/mL",
    value: 24,
    low: 30,
    high: 100,
    status: "preliminary",
    confidence: 0.82,
  },
  // Ferritin — slightly high, verified
  { code: "2276-4", display: "Ferritin", panel: "cmp", unit: "ng/mL", value: 412, low: 30, high: 400 },
];

function interpretationFor(value: number, low: number | null, high: number | null): LabResult["interpretation"] {
  if (high != null && value > high) return "H";
  if (low != null && value < low) return "L";
  return "N";
}

export function buildLabs(): LabResult[] {
  const collectedBase = MOCK_NOW - 5 * MS_PER_DAY;
  return LAB_SEEDS.map((s, idx) => {
    const collected = new Date(
      collectedBase - (s.daysAgo ?? 0) * MS_PER_DAY,
    ).toISOString();
    return {
      id: `lab-${idx}-${s.code}`,
      analyte_code: s.code,
      display: s.display,
      panel: s.panel,
      value: s.value,
      value_text: null,
      unit: s.unit,
      ref_low: s.low,
      ref_high: s.high,
      ref_text: s.refText ?? null,
      interpretation: interpretationFor(s.value, s.low, s.high),
      collected_at: collected,
      verification_status: s.status ?? "final",
      confidence: s.confidence ?? 0.98,
    };
  });
}

/** History for a single analyte (for lab trend charts with reference bands). */
export function buildLabHistory(code: string): LabResult[] {
  const seed = LAB_SEEDS.find((s) => s.code === code) ?? LAB_SEEDS[0]!;
  const out: LabResult[] = [];
  const draws = 6;
  for (let d = draws - 1; d >= 0; d--) {
    const collected = new Date(MOCK_NOW - (5 + d * 90) * MS_PER_DAY).toISOString();
    const drift = noise(seed.code.length * 13, d) * (seed.value * 0.06);
    const value = Number((seed.value + drift).toFixed(2));
    out.push({
      id: `lab-hist-${code}-${d}`,
      analyte_code: seed.code,
      display: seed.display,
      panel: seed.panel,
      value,
      value_text: null,
      unit: seed.unit,
      ref_low: seed.low,
      ref_high: seed.high,
      ref_text: seed.refText ?? null,
      interpretation: interpretationFor(value, seed.low, seed.high),
      collected_at: collected,
      verification_status: "final",
      confidence: 0.98,
    });
  }
  return out;
}

// ---------------------------------------------------------------------------
// Consent / egress / models / sync.
// ---------------------------------------------------------------------------

export function buildConsent(): ConsentEntry[] {
  return [
    { provider: "ollama", opted_in: true },
    { provider: "anthropic", opted_in: false },
    { provider: "openai", opted_in: false },
  ];
}

export function buildEgress(): EgressEvent[] {
  const events: EgressEvent[] = [];
  for (let i = 0; i < 6; i++) {
    const r = mulberry32(300 + i);
    events.push({
      at: new Date(MOCK_NOW - i * 3_600_000 * 7).toISOString(),
      provider: i % 2 === 0 ? "anthropic" : "openai",
      model: i % 2 === 0 ? "claude-haiku-4-5" : "gpt-4o-mini",
      host: i % 2 === 0 ? "api.anthropic.com" : "api.openai.com",
      input_tokens: 400 + Math.floor(r() * 3000),
      output_tokens: 120 + Math.floor(r() * 900),
    });
  }
  return events;
}

export const MODEL_ALIASES: ModelAlias[] = [
  { alias: "local-default", label: "Qwen3-32B (local)", is_local: true, is_egress: false },
  { alias: "claude-haiku", label: "Claude Haiku 4.5", is_local: false, is_egress: true },
  { alias: "claude-opus", label: "Claude Opus 4.8", is_local: false, is_egress: true },
  { alias: "gpt", label: "GPT (OpenAI)", is_local: false, is_egress: true },
];

export function buildSyncState(): SyncState {
  return {
    source: "connect_api",
    watermark_date: isoDate(dayStart(DAYS - 2)),
    last_sync_at: new Date(MOCK_NOW - 4 * 3_600_000).toISOString(),
    last_sync_status: "ok",
    circuit_open: false,
  };
}

/** Every LOINC/local code that has a generated timeseries. */
export const AVAILABLE_TIMESERIES = METRIC_SPECS.map((s) => ({
  loinc: s.loinc,
  display: s.display,
  unit: s.unit,
  isOfficial: s.isOfficial,
}));
