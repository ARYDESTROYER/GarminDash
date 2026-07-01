/**
 * Labs feature — shared helpers, derived getters, and small vocabularies.
 *
 * Everything here is page-local (per the ownership rules). Where the shared
 * mock/types don't expose a field we need (per-analyte trend history, panel
 * display names, a status bucket for interpretation, the UCUM picklist) we
 * derive it here rather than editing lib/*.
 */

import type {
  Interpretation,
  LabResult,
  StatusLevel,
  VerificationStatus,
} from "@/lib/types";
// buildLabHistory is an EXPORTED getter in the mock dataset; importing it is
// reading, not editing. It gives us a realistic multi-draw trend per analyte.
import { buildLabHistory } from "@/lib/mock/dataset";

/** Human panel labels (mock uses short slugs). */
export const PANEL_LABELS: Record<string, string> = {
  lipid: "Lipid Panel",
  cbc: "CBC",
  cmp: "CMP",
  hba1c: "HbA1c",
  "vitamin-d": "Vitamin D",
};

export function panelLabel(panel: string): string {
  return PANEL_LABELS[panel] ?? panel.toUpperCase();
}

/** Verification-status → status channel (level + label + verb). */
export interface VerificationMeta {
  level: StatusLevel;
  label: string;
}

export const VERIFICATION_META: Record<VerificationStatus, VerificationMeta> = {
  registered: { level: "info", label: "Registered" },
  preliminary: { level: "warning", label: "Preliminary" },
  final: { level: "normal", label: "Final" },
  amended: { level: "info", label: "Amended" },
  corrected: { level: "info", label: "Corrected" },
  cancelled: { level: "critical", label: "Cancelled" },
  "entered-in-error": { level: "critical", label: "Entered in error" },
  unknown: { level: "info", label: "Unknown" },
};

/** A row is preliminary (needs review) — flag & exclude from trend line. */
export function isPreliminary(row: LabResult): boolean {
  return row.verification_status === "preliminary";
}

/** Interpretation flag → status level (color+icon channel). */
export function interpretationStatus(flag: Interpretation): StatusLevel {
  switch (flag) {
    case "N":
      return "normal";
    case "H":
    case "L":
    case "A":
      return "warning";
    case "HH":
    case "LL":
      return "critical";
    default:
      return "info";
  }
}

/** Long-form interpretation label for the status channel text. */
export function interpretationLabel(flag: Interpretation): string {
  switch (flag) {
    case "N":
      return "In range";
    case "H":
      return "High";
    case "L":
      return "Low";
    case "HH":
      return "Critical high";
    case "LL":
      return "Critical low";
    case "A":
      return "Abnormal";
    default:
      return "Unknown";
  }
}

/** True when a value sits outside its reference band (either bound). */
export function isOutOfRange(
  value: number | null,
  low: number | null,
  high: number | null,
): boolean {
  if (value == null) return false;
  if (high != null && value > high) return true;
  if (low != null && value < low) return true;
  return false;
}

/** Format a reference range for display (mg/dL, "<100", "30–100", etc.). */
export function formatRefRange(row: {
  ref_low: number | null;
  ref_high: number | null;
  ref_text: string | null;
}): string {
  if (row.ref_text) return row.ref_text;
  const { ref_low, ref_high } = row;
  if (ref_low != null && ref_high != null) return `${ref_low}–${ref_high}`;
  if (ref_high != null) return `≤ ${ref_high}`;
  if (ref_low != null) return `≥ ${ref_low}`;
  return "—";
}

/** One point on an analyte trend chart. */
export interface TrendPoint {
  t: number; // epoch ms (x)
  value: number;
  refLow: number | null;
  refHigh: number | null;
  outOfRange: boolean;
}

/**
 * Per-analyte trend history for the reference-band chart. Prefers the mock's
 * multi-draw history; appends the *current* verified reading so the latest
 * point is always shown. Preliminary rows are excluded from the trend line
 * (they are unverified) — the caller passes only the current row's code and we
 * simply don't add the current point when it is preliminary.
 */
export function analyteTrend(row: LabResult): TrendPoint[] {
  const history = buildLabHistory(row.analyte_code);
  const points: TrendPoint[] = history.map((h) => ({
    t: new Date(h.collected_at).getTime(),
    value: h.value ?? 0,
    refLow: h.ref_low,
    refHigh: h.ref_high,
    outOfRange: isOutOfRange(h.value, h.ref_low, h.ref_high),
  }));

  // Add the current draw as the most-recent point, unless preliminary.
  if (!isPreliminary(row) && row.value != null) {
    points.push({
      t: new Date(row.collected_at).getTime(),
      value: row.value,
      refLow: row.ref_low,
      refHigh: row.ref_high,
      outOfRange: isOutOfRange(row.value, row.ref_low, row.ref_high),
    });
  }

  return points
    .sort((a, b) => a.t - b.t)
    // Dedupe identical timestamps (history base + current can collide).
    .filter((p, i, arr) => i === 0 || p.t !== arr[i - 1]!.t);
}

/**
 * UCUM picklist for the review / edit workflows. Case-sensitive per the
 * contract (mg/dL, mmol/L, /min, ms, %). Kept small and lab-relevant.
 */
export const UCUM_UNITS: Array<{ code: string; label: string }> = [
  { code: "mg/dL", label: "mg/dL — milligram per deciliter" },
  { code: "mmol/L", label: "mmol/L — millimole per liter" },
  { code: "g/dL", label: "g/dL — gram per deciliter" },
  { code: "%", label: "% — percent" },
  { code: "U/L", label: "U/L — unit per liter" },
  { code: "ng/mL", label: "ng/mL — nanogram per milliliter" },
  { code: "10*3/uL", label: "10*3/uL — thousand per microliter" },
  { code: "10*6/uL", label: "10*6/uL — million per microliter" },
  { code: "mL/min/{1.73_m2}", label: "mL/min/1.73m² — eGFR" },
  { code: "/min", label: "/min — per minute" },
  { code: "ms", label: "ms — millisecond" },
];

/** Confidence → status bucket (low confidence extractions want review). */
export function confidenceStatus(confidence: number): StatusLevel {
  if (confidence >= 0.95) return "normal";
  if (confidence >= 0.85) return "info";
  if (confidence >= 0.7) return "warning";
  return "critical";
}
