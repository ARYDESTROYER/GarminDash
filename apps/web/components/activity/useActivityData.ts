"use client";

/**
 * Activity-page data derivations.
 *
 * The bundled mock dataset (and the real API) only exposes daily timeseries per
 * LOINC. Everything the Activity page needs beyond raw steps — training load,
 * ACWR, and intensity minutes — is DERIVED here in the page's own layer so we
 * never edit lib/mock (per the build contract). All getters are pure functions
 * of the fetched timeseries, so they stay deterministic.
 */

import * as React from "react";

import { useTimeseries } from "@/lib/queries";
import type { TimeseriesResponse } from "@/lib/types";

/** LOINC / local codes this page reads. */
export const LOINC = {
  steps: "41950-7",
  heartRate: "8867-4",
  stress: "GD-STRESS",
  bodyBattery: "GD-BODYBATTERY",
  respiration: "9279-1",
} as const;

export interface DailyPoint {
  /** UTC midnight epoch ms for the calendar day. */
  ms: number;
  /** ISO calendar date (YYYY-MM-DD). */
  date: string;
  steps: number;
  /** Estimated training load (arbitrary units) for the day. */
  load: number;
  /** Acute:chronic workload ratio (7d EWMA / 28d EWMA), or null until warm. */
  acwr: number | null;
  /** Moderate-intensity minutes for the day. */
  moderate: number;
  /** Vigorous-intensity minutes for the day. */
  vigorous: number;
}

/** ACWR "sweet spot" band from the injury-prevention literature. */
export const ACWR_LOW = 0.8;
export const ACWR_HIGH = 1.3;

/** Exponentially-weighted moving average over the tail of a series. */
function ewma(values: number[], index: number, span: number): number {
  const alpha = 2 / (span + 1);
  let acc = values[0] ?? 0;
  for (let i = 1; i <= index; i++) {
    acc = alpha * (values[i] ?? 0) + (1 - alpha) * acc;
  }
  return acc;
}

/**
 * Derive a per-day activity record from the steps timeseries. Training load is
 * modelled as a saturating function of daily steps (steps are the only volume
 * signal in the mock), and intensity minutes are split off the same volume with
 * a deterministic day-of-week weighting so the stacked bars have texture.
 */
export function deriveDaily(steps: TimeseriesResponse | undefined): DailyPoint[] {
  if (!steps || steps.points.length === 0) return [];

  const loads: number[] = steps.points.map(([, v]) => {
    // Saturating load: rewards volume but with diminishing returns (~0..100).
    return Math.round(Math.min(100, Math.sqrt(Math.max(0, v)) * 0.95));
  });

  return steps.points.map(([ms, v], i) => {
    const acute = ewma(loads, i, 7);
    const chronic = ewma(loads, i, 28);
    // Only surface ACWR once the chronic window is reasonably warm.
    const acwr = i >= 14 && chronic > 1 ? Number((acute / chronic).toFixed(2)) : null;

    const dow = new Date(ms).getUTCDay();
    const active = Math.max(0, Math.round(v / 220)); // ~active minutes proxy
    const vigShare = dow === 2 || dow === 4 || dow === 6 ? 0.42 : 0.22;
    const vigorous = Math.round(active * vigShare);
    const moderate = Math.max(0, active - vigorous);

    return {
      ms,
      date: new Date(ms).toISOString().slice(0, 10),
      steps: Math.round(v),
      load: loads[i] ?? 0,
      acwr,
      moderate,
      vigorous,
    };
  });
}

/** Quantile thresholds (5-bucket) over a numeric series, ignoring zeros. */
export function quantileThresholds(values: number[]): number[] {
  const sorted = values.filter((v) => v > 0).sort((a, b) => a - b);
  if (sorted.length === 0) return [0, 0, 0, 0];
  const at = (q: number) =>
    sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))] ?? 0;
  return [at(0.2), at(0.4), at(0.6), at(0.8)];
}

export interface ActivitySummary {
  weeklySteps: number;
  weeklyIntensity: number;
  /** WHO guideline is 150 moderate-equivalent min/week. */
  intensityGoal: number;
  latestAcwr: number | null;
  /** Whether latest ACWR is inside the sweet spot. */
  acwrInBand: boolean | null;
  streak: number;
}

/** Roll up headline KPIs from the derived daily records. */
export function summarize(daily: DailyPoint[]): ActivitySummary {
  const last7 = daily.slice(-7);
  const weeklySteps = last7.reduce((s, d) => s + d.steps, 0);
  // Moderate-equivalent minutes: vigorous counts double toward the WHO goal.
  const weeklyIntensity = last7.reduce(
    (s, d) => s + d.moderate + d.vigorous * 2,
    0,
  );
  const latest = [...daily].reverse().find((d) => d.acwr != null);
  const latestAcwr = latest?.acwr ?? null;
  const acwrInBand =
    latestAcwr == null ? null : latestAcwr >= ACWR_LOW && latestAcwr <= ACWR_HIGH;

  // Consecutive most-recent days meeting a 5k-step floor.
  let streak = 0;
  for (let i = daily.length - 1; i >= 0; i--) {
    if ((daily[i]?.steps ?? 0) >= 5000) streak++;
    else break;
  }

  return {
    weeklySteps,
    weeklyIntensity,
    intensityGoal: 150,
    latestAcwr,
    acwrInBand,
    streak,
  };
}

export interface ActivityData {
  daily: DailyPoint[];
  summary: ActivitySummary;
}

/** Fetch the underlying steps stream and expose all derived activity data. */
export function useActivityData() {
  const steps = useTimeseries({ loinc: LOINC.steps, agg: "raw" });

  const derived: ActivityData | null = React.useMemo(() => {
    if (!steps.data) return null;
    const daily = deriveDaily(steps.data);
    return { daily, summary: summarize(daily) };
  }, [steps.data]);

  return {
    data: derived,
    isLoading: steps.isLoading,
    isError: steps.isError,
    error: steps.error,
    refetch: steps.refetch,
  };
}
