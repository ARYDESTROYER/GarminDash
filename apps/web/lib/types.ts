/**
 * TypeScript mirrors of every API response shape in docs/BUILD_CONTRACT.md §
 * "API response shapes". These are the contract between the frontend and the
 * FastAPI backend. The MSW mocks and the bundled mock dataset both conform to
 * these shapes so the app renders identically with or without a backend.
 */

/** FHIR Observation.status lifecycle used by the lab verification workflow. */
export type VerificationStatus =
  | "registered"
  | "preliminary"
  | "final"
  | "amended"
  | "corrected"
  | "cancelled"
  | "entered-in-error"
  | "unknown";

/** Server-computed interpretation flag (v3-ObservationInterpretation subset). */
export type Interpretation = "N" | "H" | "L" | "HH" | "LL" | "A" | null;

/** Qualitative status bucket used across the UI status channel. */
export type StatusLevel = "normal" | "warning" | "critical" | "info";

/**
 * GET /api/metrics/timeseries?loinc=&start=&end=&agg=avg|min|max|raw
 * points are columnar-friendly [epoch_ms, value] tuples sorted ascending.
 */
export interface TimeseriesResponse {
  loinc: string;
  unit: string;
  points: Array<[number, number]>;
}

export type Aggregation = "avg" | "min" | "max" | "raw";

/** One KPI row in GET /api/metrics/today. */
export interface TodayMetric {
  metric_key: string;
  loinc: string;
  display: string;
  value: number | null;
  unit: string;
  as_of: string; // ISO 8601 UTC
  delta_7d: number | null;
  is_official: boolean;
}

/** A single contributor to the readiness composite. */
export interface ReadinessContribution {
  key: string; // e.g. "sleep" | "hrv" | "stress"
  label: string;
  value: number; // 0..100 contribution
  weight: number; // 0..1
}

/** Readiness gauge payload (derived Observation, category survey). */
export interface Readiness {
  score: number; // 0..100
  baseline: number; // 0..100 rolling baseline
  delta: number; // signed vs baseline
  as_of: string; // ISO 8601 UTC
  level: StatusLevel;
  contributions: ReadinessContribution[];
}

/** GET /api/metrics/today */
export interface TodayResponse {
  metrics: TodayMetric[];
  readiness: Readiness;
}

/** One analyte row in GET /api/labs. */
export interface LabResult {
  id: string;
  analyte_code: string; // LOINC
  display: string;
  panel: string; // e.g. "lipid" | "cbc" | "cmp"
  value: number | null;
  value_text: string | null;
  unit: string;
  ref_low: number | null;
  ref_high: number | null;
  ref_text: string | null;
  interpretation: Interpretation;
  collected_at: string; // ISO 8601 UTC (specimen collection date)
  verification_status: VerificationStatus;
  confidence: number; // 0..1
}

/** GET /api/labs?panel=&status= */
export interface LabsResponse {
  results: LabResult[];
}

/** POST /api/labs/{id}/verify body. */
export interface LabVerifyRequest {
  status: "final" | "amended" | "entered-in-error";
  value?: number;
  unit?: string;
}

/** One provider consent toggle. GET/PUT /api/settings/consent. */
export interface ConsentEntry {
  provider: string;
  opted_in: boolean;
}

/** One egress audit event. GET /api/settings/egress. */
export interface EgressEvent {
  at: string; // ISO 8601 UTC
  provider: string;
  model: string;
  host: string;
  input_tokens: number;
  output_tokens: number;
}

export interface EgressResponse {
  events: EgressEvent[];
}

/** Chat message role + parts, mirroring the AI SDK UIMessage surface. */
export type ChatRole = "system" | "user" | "assistant";

export interface ChatMessage {
  id: string;
  role: ChatRole;
  content: string;
  createdAt?: string;
}

/** POST /api/chat body. */
export interface ChatRequest {
  messages: ChatMessage[];
  model: string; // alias
}

/** A selectable model alias in the in-conversation picker. */
export interface ModelAlias {
  alias: string;
  label: string;
  is_local: boolean;
  is_egress: boolean;
}

/** Sync state surfaced on the Today page / Settings. */
export interface SyncState {
  source: string;
  watermark_date: string; // YYYY-MM-DD
  last_sync_at: string; // ISO 8601 UTC
  last_sync_status: string;
  circuit_open: boolean;
}
