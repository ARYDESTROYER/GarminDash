"use client";

import { AlertTriangle, LineChart, RefreshCw } from "lucide-react";
import * as React from "react";

import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";

import { MetricLegend } from "./metric-legend";
import { MetricMultiSelect } from "./metric-multi-select";
import {
  DEFAULT_RANGE,
  DEFAULT_SELECTED,
  RANGE_PRESETS,
} from "./metrics";
import { RangePresets } from "./range-presets";
import { TrendsChart } from "./trends-chart";
import { TrendsOverview } from "./trends-overview";
import { useTrendsData } from "./use-trends-data";

const MAX_METRICS = 5;
const DAY_SEC = 86_400;

/** Root Trends experience: selection + range + synced dense charts. */
export function TrendsView() {
  const [selected, setSelected] = React.useState<string[]>(DEFAULT_SELECTED);
  const [range, setRange] = React.useState<string>(DEFAULT_RANGE);
  const [normalize, setNormalize] = React.useState(false);
  // Explicit brush window (epoch seconds); null = follow the range preset.
  const [brush, setBrush] = React.useState<[number, number] | null>(null);

  const { metrics, isLoading, isError, isEmpty, extent, refetch } =
    useTrendsData(selected);

  // Measure the plot width to pick an LTTB target (~2x pixel width).
  const chartWrapRef = React.useRef<HTMLDivElement | null>(null);
  const [pixelWidth, setPixelWidth] = React.useState(800);
  React.useEffect(() => {
    const el = chartWrapRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setPixelWidth(el.clientWidth || 800));
    ro.observe(el);
    setPixelWidth(el.clientWidth || 800);
    return () => ro.disconnect();
  }, []);

  const toggleMetric = React.useCallback((loinc: string) => {
    setSelected((prev) =>
      prev.includes(loinc)
        ? prev.filter((l) => l !== loinc)
        : prev.length >= MAX_METRICS
          ? prev
          : [...prev, loinc],
    );
  }, []);

  // Reset the manual brush whenever the range preset changes.
  const onRangeChange = React.useCallback((key: string) => {
    setRange(key);
    setBrush(null);
  }, []);

  // Compute the effective visible window from the preset (or the manual brush).
  const window = React.useMemo<[number, number] | null>(() => {
    if (!extent) return null;
    if (brush) return brush;
    const preset = RANGE_PRESETS.find((p) => p.key === range);
    const [, end] = extent;
    if (!preset || preset.days == null) return extent;
    const start = Math.max(extent[0], end - preset.days * DAY_SEC);
    return [start, end];
  }, [extent, brush, range]);

  const headerActions = (
    <div className="flex flex-wrap items-center gap-2">
      <MetricMultiSelect
        selected={selected}
        onToggle={toggleMetric}
        max={MAX_METRICS}
      />
      <Button
        variant={normalize ? "secondary" : "outline"}
        size="sm"
        aria-pressed={normalize}
        onClick={() => setNormalize((v) => !v)}
        title="Normalize each metric to a 0–100 index for cross-metric comparison"
      >
        Normalize
      </Button>
      <RangePresets value={range} onChange={onRangeChange} />
      <Button
        variant="ghost"
        size="icon"
        aria-label="Refresh"
        onClick={() => refetch()}
      >
        <RefreshCw className={cn(isLoading && "animate-spin")} aria-hidden />
      </Button>
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="text-sm text-muted-foreground">
          {window ? (
            <span className="tabular-nums">
              {formatDate(window[0] * 1000)} – {formatDate(window[1] * 1000)}
            </span>
          ) : (
            <span>Select metrics to compare</span>
          )}
        </div>
        {headerActions}
      </div>

      <Card>
        <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2">
              <LineChart className="size-4 text-primary" aria-hidden />
              Multi-metric time series
            </CardTitle>
            <CardDescription>
              LTTB-downsampled with a min/max envelope on the primary metric.
              Scroll to zoom, shift-drag to pan, double-click to reset.
            </CardDescription>
          </div>
          {selected.length >= MAX_METRICS ? (
            <StatusBadge status="info" variant="soft" label={`${MAX_METRICS} max`} />
          ) : null}
        </CardHeader>
        <CardContent>
          <div ref={chartWrapRef}>
            {isLoading ? (
              <ChartSkeleton />
            ) : isError ? (
              <ErrorState onRetry={refetch} />
            ) : isEmpty || !window || metrics.length === 0 ? (
              <EmptyState hasSelection={selected.length > 0} />
            ) : (
              <div className="space-y-3">
                <TrendsChart
                  metrics={metrics}
                  window={window}
                  normalize={normalize}
                  pixelWidth={pixelWidth}
                />
                {extent && metrics[0] ? (
                  <div className="border-t border-border pt-3">
                    <p className="mb-1 text-xs font-medium text-muted-foreground">
                      Overview &amp; brush · drag to change window
                    </p>
                    <TrendsOverview
                      metric={metrics[0]}
                      extent={extent}
                      window={window}
                      onWindowChange={setBrush}
                    />
                  </div>
                ) : null}
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {!isLoading && !isError && metrics.length > 0 && window ? (
        <MetricLegend
          metrics={metrics}
          window={window}
          onRemove={toggleMetric}
        />
      ) : null}
    </div>
  );
}

function ChartSkeleton() {
  return (
    <div className="space-y-3">
      <div className="flex gap-2">
        <Skeleton className="h-5 w-28" />
        <Skeleton className="h-5 w-24" />
        <Skeleton className="h-5 w-20" />
      </div>
      <Skeleton className="h-[300px] w-full" />
      <Skeleton className="h-[72px] w-full" />
    </div>
  );
}

function ErrorState({ onRetry }: { onRetry: () => void }) {
  return (
    <div className="flex h-[300px] flex-col items-center justify-center gap-3 text-center">
      <StatusBadge status="critical" label="Failed to load" />
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <AlertTriangle className="size-4" aria-hidden />
        Couldn&apos;t fetch timeseries data.
      </p>
      <Button variant="outline" size="sm" onClick={onRetry}>
        <RefreshCw aria-hidden />
        Retry
      </Button>
    </div>
  );
}

function EmptyState({ hasSelection }: { hasSelection: boolean }) {
  return (
    <div className="flex h-[300px] flex-col items-center justify-center gap-3 text-center">
      <LineChart className="size-8 text-muted-foreground" aria-hidden />
      <StatusBadge status="info" variant="soft" label="No data" />
      <p className="max-w-xs text-sm text-muted-foreground">
        {hasSelection
          ? "The selected metrics have no points in this dataset."
          : "Add one or more metrics to start comparing trends."}
      </p>
    </div>
  );
}
