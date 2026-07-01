"use client";

import { X } from "lucide-react";

import { StatusIcon } from "@/components/status";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";

import { sliceRange } from "./lttb";
import { trendStatus } from "./metrics";
import type { PreparedMetric } from "./use-trends-data";

interface MetricLegendProps {
  metrics: PreparedMetric[];
  /** Visible window [startSec, endSec] the stats are computed over. */
  window: [number, number];
  onRemove: (loinc: string) => void;
}

interface MetricStats {
  min: number;
  max: number;
  avg: number;
  latest: number;
  delta: number;
  spread: number;
}

function computeStats(m: PreparedMetric, win: [number, number]): MetricStats | null {
  const { y } = sliceRange(m.x, m.y, win[0], win[1]);
  if (y.length === 0) return null;
  let min = Infinity;
  let max = -Infinity;
  let sum = 0;
  for (const v of y) {
    if (v < min) min = v;
    if (v > max) max = v;
    sum += v;
  }
  const first = y[0]!;
  const latest = y[y.length - 1]!;
  return {
    min,
    max,
    avg: sum / y.length,
    latest,
    delta: latest - first,
    spread: max - min,
  };
}

/**
 * Dense legend + per-metric summary. Each row shows its color swatch, name, and
 * min/avg/max/latest over the visible window, plus a trend StatusIcon (icon =
 * non-color channel). The remove button keeps the chart legible.
 */
export function MetricLegend({ metrics, window: win, onRemove }: MetricLegendProps) {
  return (
    <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
      {metrics.map((m) => {
        const stats = computeStats(m, win);
        const status = stats ? trendStatus(stats.delta, stats.spread) : "info";
        return (
          <li
            key={m.loinc}
            className="flex items-center gap-3 rounded-md border border-border bg-card/40 px-3 py-2"
          >
            <span
              aria-hidden
              className="size-2.5 shrink-0 rounded-full"
              style={{ backgroundColor: m.color }}
            />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5">
                <span className="truncate text-sm font-medium">
                  {m.display}
                </span>
                <StatusIcon status={status} className="size-3.5" />
              </div>
              {stats ? (
                <dl className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted-foreground tabular-nums">
                  <div className="flex gap-1">
                    <dt className="text-muted-foreground/70">now</dt>
                    <dd className="font-medium text-foreground">
                      {formatNumber(stats.latest, 1)}
                    </dd>
                  </div>
                  <div className="flex gap-1">
                    <dt className="text-muted-foreground/70">avg</dt>
                    <dd>{formatNumber(stats.avg, 1)}</dd>
                  </div>
                  <div className="flex gap-1">
                    <dt className="text-muted-foreground/70">min</dt>
                    <dd>{formatNumber(stats.min, 1)}</dd>
                  </div>
                  <div className="flex gap-1">
                    <dt className="text-muted-foreground/70">max</dt>
                    <dd>{formatNumber(stats.max, 1)}</dd>
                  </div>
                </dl>
              ) : (
                <p className="mt-0.5 text-xs text-muted-foreground">
                  No data in window
                </p>
              )}
            </div>
            <button
              type="button"
              onClick={() => onRemove(m.loinc)}
              aria-label={`Remove ${m.display}`}
              className={cn(
                "rounded p-1 text-muted-foreground outline-none transition-colors",
                "hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
              )}
            >
              <X className="size-3.5" aria-hidden />
            </button>
          </li>
        );
      })}
    </ul>
  );
}
