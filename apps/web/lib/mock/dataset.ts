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
  LabUploadResponse,
  LabUploadRow,
  ModelsResponse,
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
  const base = LAB_SEEDS.map((s, idx): LabResult => {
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
  // Uploads first (newest), mirroring the backend's mock upload store.
  return [...uploadedLabRows(), ...base];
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
// Lab report upload simulation (POST /api/labs/upload in mock mode).
//
// Deterministic: the same "report" comes back for any accepted file, so the
// upload → review → table flow is demoable and Playwright-testable with zero
// network. Coded rows land in an in-process store that buildLabs() merges,
// mirroring the backend's mock upload store (deduped on ingest_key).
// ---------------------------------------------------------------------------

interface UploadSeed {
  code: string | null;
  display: string;
  panel: string | null;
  value: number;
  unit: string;
  low: number | null;
  high: number | null;
  status: LabResult["verification_status"];
  confidence: number;
  reasons: string[];
}

const UPLOAD_COLLECTED_AT = "2026-06-24T08:12:00Z";
const UPLOAD_REPORT_DATE = "2026-06-24";

const UPLOAD_SEEDS: UploadSeed[] = [
  { code: "3016-3", display: "TSH", panel: "thyroid", value: 2.31, unit: "m[IU]/L", low: 0.45, high: 4.5, status: "final", confidence: 0.97, reasons: [] },
  { code: "3024-7", display: "Free T4", panel: "thyroid", value: 1.18, unit: "ng/dL", low: 0.82, high: 1.77, status: "final", confidence: 0.96, reasons: [] },
  { code: "4548-4", display: "Hemoglobin A1c", panel: "diabetes", value: 5.3, unit: "%", low: null, high: 5.7, status: "final", confidence: 0.99, reasons: [] },
  { code: "2132-9", display: "Vitamin B12", panel: "vitamins", value: 486, unit: "pg/mL", low: 232, high: 1245, status: "final", confidence: 0.95, reasons: [] },
  { code: "2284-8", display: "Folate", panel: "vitamins", value: 12.4, unit: "ng/mL", low: 3, high: null, status: "final", confidence: 0.93, reasons: [] },
  { code: "2276-4", display: "Ferritin", panel: "iron", value: 148, unit: "ng/mL", low: 30, high: 400, status: "final", confidence: 0.97, reasons: [] },
  { code: "2498-4", display: "Iron", panel: "iron", value: 98, unit: "ug/dL", low: 38, high: 169, status: "final", confidence: 0.96, reasons: [] },
  { code: "30522-7", display: "hs-CRP", panel: "inflammation", value: 0.8, unit: "mg/L", low: null, high: 3, status: "final", confidence: 0.98, reasons: [] },
  { code: "2986-8", display: "Testosterone, Total", panel: "hormones", value: 542, unit: "ng/dL", low: 264, high: 916, status: "preliminary", confidence: 0.81, reasons: ["low_confidence"] },
  { code: "33863-2", display: "Cystatin C", panel: "renal", value: 0.92, unit: "mg/L", low: 0.53, high: 0.95, status: "preliminary", confidence: 0.78, reasons: ["low_confidence", "unit_uncertain"] },
  { code: null, display: "Reticulocyte Hemoglobin", panel: null, value: 32.1, unit: "pg", low: 28, high: 36, status: "preliminary", confidence: 0.55, reasons: ["no_loinc_match"] },
];

/** In-process store of coded uploaded rows (single tab, single session). */
const UPLOADED_ROWS: LabResult[] = [];
const UPLOADED_KEYS = new Set<string>();

function uploadedLabRows(): LabResult[] {
  return [...UPLOADED_ROWS].reverse(); // newest first
}

/** Clear the mock upload store (tests). */
export function resetMockUploads(): void {
  UPLOADED_ROWS.length = 0;
  UPLOADED_KEYS.clear();
}

/** Deterministic short hex digest from a string (stands in for sha256). */
function mockDigest(input: string): string {
  let h = 2166136261;
  for (let i = 0; i < input.length; i++) {
    h ^= input.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  const r = mulberry32(h >>> 0);
  let out = "";
  for (let i = 0; i < 8; i++) {
    out += Math.floor(r() * 0xffffffff)
      .toString(16)
      .padStart(8, "0");
  }
  return out;
}

/** Simulated POST /api/labs/upload: same pipeline output shape as the backend. */
export function buildLabUpload(filename: string): LabUploadResponse {
  const rows: LabUploadRow[] = UPLOAD_SEEDS.map((s) => ({
    analyte_code: s.code,
    display: s.display,
    analyte_name: s.display,
    value: s.value,
    unit: s.unit,
    ref_low: s.low,
    ref_high: s.high,
    interpretation: interpretationFor(s.value, s.low, s.high),
    collected_at: UPLOAD_COLLECTED_AT,
    verification_status: s.status,
    confidence: s.confidence,
    panel: s.panel,
    needs_review: s.status !== "final",
    review_reasons: s.reasons,
    ingest_key: s.code ? `${s.code}|${UPLOAD_REPORT_DATE}|${s.value}` : null,
    source: "upload",
  }));

  // Persist coded rows so GET /api/labs (mock) shows them after invalidation.
  rows.forEach((row, i) => {
    if (!row.analyte_code || !row.ingest_key) return;
    if (UPLOADED_KEYS.has(row.ingest_key)) return;
    UPLOADED_KEYS.add(row.ingest_key);
    UPLOADED_ROWS.push({
      id: `upload-${i}-${row.analyte_code}`,
      analyte_code: row.analyte_code,
      display: row.display,
      panel: row.panel,
      value: typeof row.value === "number" ? row.value : null,
      value_text: typeof row.value === "string" ? row.value : null,
      unit: row.unit,
      ref_low: row.ref_low,
      ref_high: row.ref_high,
      ref_text: null,
      interpretation: row.interpretation,
      collected_at: row.collected_at,
      verification_status: row.verification_status,
      confidence: row.confidence,
    });
  });

  const coded = rows.filter((r) => r.analyte_code != null);
  const panels: Record<string, number> = {};
  for (const r of coded) {
    if (r.panel) panels[r.panel] = (panels[r.panel] ?? 0) + 1;
  }

  return {
    report: {
      filename,
      pdf_hash: mockDigest(filename),
      lab_name: "Quest Diagnostics",
      vendor: "quest",
      report_date: UPLOAD_REPORT_DATE,
      page_count: 3,
      pages_scanned: 3,
      parser: "deterministic",
      uploaded_at: new Date(MOCK_NOW).toISOString(),
    },
    summary: {
      analytes_total: rows.length,
      coded: coded.length,
      uncoded: rows.length - coded.length,
      needs_review: rows.filter((r) => r.needs_review).length,
      auto_final: rows.filter((r) => r.verification_status === "final").length,
      panels,
      unmatched_lines: [
        "FASTING: YES   COLLECTED 06/24/2026 08:12",
        "Values obtained with different assay methods cannot be used interchangeably.",
      ],
    },
    results: rows,
  };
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

/** Model registry, mirroring GET /api/chat/models exactly. */
export const MODELS_RESPONSE: ModelsResponse = {
  models: [
    { alias: "local-default", provider: "ollama", model: "qwen3:32b", local: true, requires_consent: false },
    { alias: "claude-haiku", provider: "anthropic", model: "claude-haiku-4-5", local: false, requires_consent: true },
    { alias: "claude-opus", provider: "anthropic", model: "claude-opus-4-8", local: false, requires_consent: true },
    { alias: "gpt", provider: "openai", model: "gpt-4.1-mini", local: false, requires_consent: true },
  ],
  default: "local-default",
};

export function buildSyncState(): SyncState {
  return {
    source: "connect_api",
    watermark_date: isoDate(dayStart(DAYS - 2)),
    last_sync_at: new Date(MOCK_NOW - 4 * 3_600_000).toISOString(),
    last_sync_status: "ok",
    circuit_open: false,
    backoff_until: null,
  };
}

/** Every LOINC/local code that has a generated timeseries. */
export const AVAILABLE_TIMESERIES = METRIC_SPECS.map((s) => ({
  loinc: s.loinc,
  display: s.display,
  unit: s.unit,
  isOfficial: s.isOfficial,
}));
