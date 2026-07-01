"use client";

import * as React from "react";

import { toColumnar } from "@/components/charts/UplotChart";
import { useTimeseriesList } from "@/lib/queries";
import type { TimeseriesResponse } from "@/lib/types";

import { METRIC_BY_LOINC, TREND_METRICS } from "./metrics";

/** A metric with columnar x/y ready to slice + downsample, plus its color. */
export interface PreparedMetric {
  loinc: string;
  display: string;
  unit: string;
  color: string;
  /** UNIX epoch seconds, ascending. */
  x: number[];
  y: number[];
}

export interface TrendsData {
  metrics: PreparedMetric[];
  isLoading: boolean;
  isError: boolean;
  /** True once loading is done and no selected metric has any points. */
  isEmpty: boolean;
  /** Full data extent in epoch seconds, or null while loading. */
  extent: [number, number] | null;
  refetch: () => void;
}

/**
 * Loads timeseries for a set of selected LOINC codes. To honor the rules of
 * hooks we call useTimeseries for EVERY catalog metric (a fixed count) and then
 * pick the selected ones — TanStack Query caches, so idle series are cheap.
 */
export function useTrendsData(selected: string[]): TrendsData {
  // One useQueries call for the fixed catalog — no rules-of-hooks violation.
  const results = useTimeseriesList(
    TREND_METRICS.map((m) => ({ loinc: m.loinc })),
  );

  const selectedResults = TREND_METRICS.map((m, i) => ({
    loinc: m.loinc,
    result: results[i]!,
  })).filter(({ loinc }) => selected.includes(loinc));

  const isLoading = selectedResults.some(({ result }) => result.isLoading);
  const isError = selectedResults.some(({ result }) => result.isError);

  const metrics = React.useMemo<PreparedMetric[]>(() => {
    // Preserve the user's selection order.
    return selected
      .map((loinc) => {
        const meta = METRIC_BY_LOINC.get(loinc);
        const idx = TREND_METRICS.findIndex((m) => m.loinc === loinc);
        const data: TimeseriesResponse | undefined =
          idx >= 0 ? results[idx]!.data : undefined;
        if (!meta || !data) return null;
        const { x, y } = toColumnar(data.points);
        return {
          loinc,
          display: meta.display,
          unit: data.unit || meta.unit,
          color: meta.color,
          x,
          y,
        } satisfies PreparedMetric;
      })
      .filter((m): m is PreparedMetric => m !== null && m.x.length > 0);
    // results identity changes when any query resolves; selected drives order.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, ...results.map((r) => r.dataUpdatedAt)]);

  const extent = React.useMemo<[number, number] | null>(() => {
    let min = Infinity;
    let max = -Infinity;
    for (const m of metrics) {
      if (m.x.length === 0) continue;
      min = Math.min(min, m.x[0]!);
      max = Math.max(max, m.x[m.x.length - 1]!);
    }
    if (!Number.isFinite(min) || !Number.isFinite(max)) return null;
    return [min, max];
  }, [metrics]);

  const refetch = React.useCallback(() => {
    for (const { result } of selectedResults) void result.refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected, ...results.map((r) => r.dataUpdatedAt)]);

  const isEmpty = !isLoading && !isError && metrics.length === 0;

  return { metrics, isLoading, isError, isEmpty, extent, refetch };
}
