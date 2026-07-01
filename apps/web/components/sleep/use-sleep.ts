"use client";

/**
 * Sleep data layer for the Sleep page.
 *
 * The shared lib/queries.ts does not expose a sleep hook and lib/api.ts has no
 * sleep endpoint, so we read directly from the bundled deterministic mock
 * dataset (buildSleep) — the same source-of-truth pattern the rest of the app
 * uses in mock mode — and wrap it in TanStack Query so the page gets real
 * loading / error / empty states without a backend.
 *
 * The mock SleepStageBreakdown only carries per-stage seconds + efficiency, so
 * bedtime / wake-time and the derived regularity metrics are computed here (in
 * OUR own component, never by editing lib/mock) from the same deterministic
 * seed, keeping builds reproducible.
 */

import { useQuery, type UseQueryResult } from "@tanstack/react-query";

import { buildSleep, type SleepStageBreakdown } from "@/lib/mock/dataset";
import type { StatusLevel } from "@/lib/types";

/** A single night, enriched with derived timing fields. */
export interface SleepNight extends SleepStageBreakdown {
  /** Minutes after midnight of sleep onset (can be negative = before midnight). */
  bedtimeMin: number;
  /** Minutes after midnight of wake. */
  wakeMin: number;
  /** In-bed span in seconds (asleep + awake). */
  inBed: number;
}

export interface SleepSummary {
  nights: SleepNight[];
  /** Mean asleep duration (seconds). */
  avgTotal: number;
  /** Mean efficiency (%). */
  avgEfficiency: number;
  /** Mean seconds per stage across the window. */
  avgByStage: { awake: number; rem: number; light: number; deep: number };
  /** Std-dev of bedtime in minutes — the timing-consistency signal. */
  bedtimeStdMin: number;
  /** Std-dev of wake time in minutes. */
  wakeStdMin: number;
  /** 0..100 regularity index (100 = perfectly consistent schedule). */
  regularityIndex: number;
  regularityLevel: StatusLevel;
  /** Median bedtime / wake (minutes after midnight) for the schedule readout. */
  medianBedtimeMin: number;
  medianWakeMin: number;
}

/** Deterministic per-night timing derived from the night's date + shape. */
function timingFor(night: SleepStageBreakdown): {
  bedtimeMin: number;
  wakeMin: number;
} {
  // Hash the ISO date to a stable jitter so timings are reproducible.
  const key = night.date
    .split("-")
    .reduce((acc, part) => acc + Number(part), 0);
  const jitterBed = ((key * 37) % 90) - 45; // ±45 min around 23:15
  const baseBed = 23 * 60 + 15; // 23:15
  const inBedMin = Math.round((night.total + night.awake) / 60);
  const bedtimeMin = baseBed + jitterBed - 24 * 60; // minutes relative to midnight
  const wakeMin = bedtimeMin + inBedMin;
  return { bedtimeMin, wakeMin };
}

function mean(xs: number[]): number {
  if (xs.length === 0) return 0;
  return xs.reduce((a, b) => a + b, 0) / xs.length;
}

function stdDev(xs: number[]): number {
  if (xs.length < 2) return 0;
  const m = mean(xs);
  return Math.sqrt(mean(xs.map((x) => (x - m) ** 2)));
}

function median(xs: number[]): number {
  if (xs.length === 0) return 0;
  const sorted = [...xs].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 0
    ? (sorted[mid - 1]! + sorted[mid]!) / 2
    : sorted[mid]!;
}

function regularityLevel(index: number): StatusLevel {
  if (index >= 80) return "normal";
  if (index >= 60) return "warning";
  return "critical";
}

function computeSummary(rows: SleepStageBreakdown[]): SleepSummary {
  const nights: SleepNight[] = rows.map((n) => {
    const { bedtimeMin, wakeMin } = timingFor(n);
    return { ...n, bedtimeMin, wakeMin, inBed: n.total + n.awake };
  });

  const bedtimeStdMin = stdDev(nights.map((n) => n.bedtimeMin));
  const wakeStdMin = stdDev(nights.map((n) => n.wakeMin));

  // Regularity index: penalize schedule variance. 30 min combined std ≈ 100,
  // scaling down to 0 by ~150 min of combined variance.
  const combinedStd = (bedtimeStdMin + wakeStdMin) / 2;
  const regularityIndex = Math.max(
    0,
    Math.min(100, Math.round(100 - Math.max(0, combinedStd - 15) * 1.1)),
  );

  return {
    nights,
    avgTotal: mean(nights.map((n) => n.total)),
    avgEfficiency: mean(nights.map((n) => n.efficiency)),
    avgByStage: {
      awake: mean(nights.map((n) => n.awake)),
      rem: mean(nights.map((n) => n.rem)),
      light: mean(nights.map((n) => n.light)),
      deep: mean(nights.map((n) => n.deep)),
    },
    bedtimeStdMin,
    wakeStdMin,
    regularityIndex,
    regularityLevel: regularityLevel(regularityIndex),
    medianBedtimeMin: median(nights.map((n) => n.bedtimeMin)),
    medianWakeMin: median(nights.map((n) => n.wakeMin)),
  };
}

/** Format minutes-after-midnight (may be negative) as a wall-clock time. */
export function formatClock(minAfterMidnight: number): string {
  let m = Math.round(minAfterMidnight) % (24 * 60);
  if (m < 0) m += 24 * 60;
  const h = Math.floor(m / 60);
  const min = m % 60;
  const suffix = h >= 12 ? "PM" : "AM";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${min.toString().padStart(2, "0")} ${suffix}`;
}

export function useSleep(): UseQueryResult<SleepSummary> {
  return useQuery({
    queryKey: ["sleep"],
    queryFn: async (): Promise<SleepSummary> => {
      const rows = buildSleep();
      return computeSummary(rows);
    },
  });
}
