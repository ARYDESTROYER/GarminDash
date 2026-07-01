/**
 * Trends metric catalog + range presets. Derived from the bundled mock's
 * AVAILABLE_TIMESERIES so the multi-select stays in sync with whatever the API
 * (or mock) can serve, without editing lib/mock.
 */

import { AVAILABLE_TIMESERIES } from "@/lib/mock/dataset";
import { seriesColor } from "@/components/charts/theme";
import type { StatusLevel } from "@/lib/types";

export interface TrendMetric {
  loinc: string;
  display: string;
  unit: string;
  isOfficial: boolean;
  /** Stable categorical color (Okabe-Ito), assigned by catalog order. */
  color: string;
}

/** The full set of selectable metrics, each with a stable color. */
export const TREND_METRICS: TrendMetric[] = AVAILABLE_TIMESERIES.map(
  (m, i) => ({
    loinc: m.loinc,
    display: m.display,
    unit: m.unit,
    isOfficial: m.isOfficial,
    color: seriesColor(i),
  }),
);

export const METRIC_BY_LOINC = new Map(
  TREND_METRICS.map((m) => [m.loinc, m]),
);

/** Default selection: three comparable cardio metrics. */
export const DEFAULT_SELECTED = ["8867-4", "40443-4", "GD-HRV-RMSSD"];

export interface RangePreset {
  key: string;
  label: string;
  /** Window length in days (null = all). */
  days: number | null;
}

export const RANGE_PRESETS: RangePreset[] = [
  { key: "7d", label: "7D", days: 7 },
  { key: "30d", label: "30D", days: 30 },
  { key: "90d", label: "90D", days: 90 },
  { key: "1y", label: "1Y", days: 365 },
];

export const DEFAULT_RANGE = "30d";

/** Simple trend direction over a window → a non-color status channel. */
export function trendStatus(delta: number, spread: number): StatusLevel {
  if (spread <= 0) return "info";
  const rel = delta / spread;
  if (rel > 0.15) return "normal";
  if (rel < -0.15) return "warning";
  return "info";
}
