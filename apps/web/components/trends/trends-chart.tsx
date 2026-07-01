"use client";

import * as React from "react";

import { UplotChart, type UplotSeriesConfig } from "@/components/charts/UplotChart";

import { lttb, sliceRange } from "./lttb";
import type { PreparedMetric } from "./use-trends-data";

const SYNC_KEY = "garmindash-trends";

interface TrendsChartProps {
  metrics: PreparedMetric[];
  /** Visible window [startSec, endSec]. */
  window: [number, number];
  /** Normalize each series to a 0..100 index for cross-metric comparison. */
  normalize: boolean;
  /** Plot pixel width used to pick the LTTB target (~2x). */
  pixelWidth: number;
  height?: number;
}

/** Min-max normalize a slice of values to 0..100 (over the visible window). */
function normalizeSeries(y: number[]): { y: number[]; scale: (v: number) => number } {
  let min = Infinity;
  let max = -Infinity;
  for (const v of y) {
    if (v < min) min = v;
    if (v > max) max = v;
  }
  const span = max - min || 1;
  const scale = (v: number) => ((v - min) / span) * 100;
  return { y: y.map(scale), scale };
}

/**
 * Main synced time-series panel. Slices each metric to the visible window,
 * LTTB-downsamples to ~2x pixel width, and draws a min/max envelope behind the
 * FIRST selected metric (LTTB can drop transient spikes). Shares its x cursor
 * with the overview via uPlot.sync.
 */
export function TrendsChart({
  metrics,
  window: win,
  normalize,
  pixelWidth,
  height = 300,
}: TrendsChartProps) {
  const prepared = React.useMemo(() => {
    const [startSec, endSec] = win;
    const target = Math.max(60, Math.round(pixelWidth * 2));

    // Shared x grid: use the densest metric's sliced x as the axis. All mock
    // series share the same daily x, so aligning on the first is exact; for
    // safety we downsample each independently and align to the first's output.
    const first = metrics[0];
    if (!first) return null;

    const firstSlice = sliceRange(first.x, first.y, startSec, endSec);
    const firstDs = lttb(firstSlice.x, firstSlice.y, target);
    const x = firstDs.x;

    const seriesData: number[][] = [];
    const seriesConfig: UplotSeriesConfig[] = [];

    metrics.forEach((m, i) => {
      const sl = sliceRange(m.x, m.y, startSec, endSec);
      const ds = lttb(sl.x, sl.y, target);
      // Align to the shared x by index (all downsampled to same target length
      // from an identical daily grid). Fall back to raw if lengths differ.
      const values = ds.y.length === x.length ? ds.y : firstDs.y.map(() => Number.NaN);
      const finalValues = normalize ? normalizeSeries(values).y : values;
      seriesData.push(finalValues);
      seriesConfig.push({
        label: `${m.display}${m.unit && m.unit !== "{score}" && m.unit !== "{steps}" ? ` (${m.unit})` : ""}`,
        stroke: m.color,
        width: i === 0 ? 2 : 1.5,
      });
    });

    // Envelope band for the first metric only (raw or normalized to match).
    const envSource = firstDs;
    const env = normalize
      ? (() => {
          const { scale } = normalizeSeries(firstDs.y);
          return {
            min: envSource.envMin.map(scale),
            max: envSource.envMax.map(scale),
          };
        })()
      : { min: envSource.envMin, max: envSource.envMax };

    const envelope = {
      min: env.min,
      max: env.max,
      fill: `color-mix(in oklab, ${first.color} 16%, transparent)`,
    };

    return { x, seriesData, seriesConfig, envelope };
  }, [metrics, win, normalize, pixelWidth]);

  if (!prepared) return null;

  return (
    <UplotChart
      key={metrics.map((m) => m.loinc).join("|")}
      x={prepared.x}
      series={prepared.seriesData}
      seriesConfig={prepared.seriesConfig}
      envelope={prepared.envelope}
      syncKey={SYNC_KEY}
      height={height}
      unit={normalize ? "index (0–100)" : metrics[0]?.unit}
      aria-label={`Trends: ${metrics.map((m) => m.display).join(", ")}`}
    />
  );
}

TrendsChart.SYNC_KEY = SYNC_KEY;
