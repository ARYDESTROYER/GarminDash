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
  /** Clinical panel slug ("lipid" | "cbc" | ...); null when uncategorized. */
  panel: string | null;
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

/** Report metadata block in the POST /api/labs/upload response. */
export interface LabUploadReport {
  filename: string;
  pdf_hash: string;
  lab_name: string | null;
  vendor: string;
  report_date: string | null; // ISO date
  page_count: number;
  pages_scanned: number;
  parser: "deterministic" | "llm";
  uploaded_at: string; // ISO 8601 UTC
  note?: string;
}

/** Summary counts in the POST /api/labs/upload response. */
export interface LabUploadSummary {
  analytes_total: number;
  coded: number;
  uncoded: number;
  needs_review: number;
  auto_final: number;
  panels: Record<string, number>;
  unmatched_lines: string[];
}

/**
 * One processed analyte row in the upload response. Uncoded rows (no LOINC
 * match) have analyte_code/panel null and always need review.
 */
export interface LabUploadRow {
  analyte_code: string | null;
  display: string;
  analyte_name: string;
  value: number | string | null;
  unit: string;
  ref_low: number | null;
  ref_high: number | null;
  interpretation: Interpretation;
  collected_at: string;
  verification_status: VerificationStatus;
  confidence: number;
  panel: string | null;
  needs_review: boolean;
  review_reasons: string[];
  ingest_key: string | null;
  source: "upload";
}

/** POST /api/labs/upload (multipart) response. */
export interface LabUploadResponse {
  report: LabUploadReport;
  summary: LabUploadSummary;
  results: LabUploadRow[];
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

/**
 * One registry entry from GET /api/chat/models. `local` models never leave the
 * device; `requires_consent` models egress to a cloud provider and are gated
 * behind the consent flow.
 */
export interface ModelInfo {
  alias: string;
  provider: string;
  model: string;
  local: boolean;
  requires_consent: boolean;
}

/** GET /api/chat/models response: the registry plus the default alias. */
export interface ModelsResponse {
  models: ModelInfo[];
  default: string;
}

/** Sync state surfaced on the Today page / Settings. GET /api/sync/status. */
export interface SyncState {
  source: string;
  watermark_date: string; // YYYY-MM-DD
  last_sync_at: string; // ISO 8601 UTC
  last_sync_status: string;
  circuit_open: boolean;
  backoff_until?: string | null; // ISO 8601 UTC while the circuit cools down
}
