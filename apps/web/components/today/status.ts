/**
 * Today-page-local heuristics mapping a KPI metric to a qualitative status
 * level. Kept in the feature folder so we don't edit shared code. Bounds are
 * loose "reasonable daily range" guides for the personal-health dashboard, not
 * clinical thresholds — every status still carries an icon + text via
 * StatusBadge (WCAG 1.4.1).
 */

import type { StatusLevel } from "@/lib/types";
import { statusForValue } from "@/components/status";

/** Soft low/high guide band per metric_key (null = unbounded on that side). */
const METRIC_BANDS: Record<string, [low: number | null, high: number | null]> = {
  "garmin.heart_rate": [45, 80],
  "garmin.resting_hr": [40, 65],
  "garmin.hrv_rmssd": [30, null],
  "garmin.steps": [6000, null],
  "garmin.body_battery": [40, null],
  "garmin.stress": [null, 50],
  "garmin.spo2": [94, null],
  "garmin.respiration": [10, 20],
  "garmin.vo2max": [40, null],
};

/** Resolve a StatusLevel for a Today KPI value. */
export function kpiStatus(
  metricKey: string,
  value: number | null,
): StatusLevel {
  const band = METRIC_BANDS[metricKey];
  if (!band) return "info";
  return statusForValue(value, band[0], band[1]);
}

/**
 * Whether a positive 7-day delta is "good" for this metric. Used to color the
 * delta chip direction (up-is-good vs up-is-bad). Lower is better for RHR and
 * stress; higher is better for HRV, steps, body battery, SpO₂, VO₂max.
 */
export function higherIsBetter(metricKey: string): boolean {
  switch (metricKey) {
    case "garmin.resting_hr":
    case "garmin.stress":
    case "garmin.respiration":
      return false;
    default:
      return true;
  }
}
