"use client";

import { ArrowDownRight, ArrowRight, ArrowUpRight, Minus } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusIcon, STATUS_COLOR } from "@/components/status";
import { useTimeseries } from "@/lib/queries";
import { formatDelta, formatRelative, formatValueUnit } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { TodayMetric } from "@/lib/types";

import { Sparkline } from "@/components/today/sparkline";
import { higherIsBetter, kpiStatus } from "@/components/today/status";

/** One KPI snapshot card: value, 7d delta chip, sparkline, status channel. */
export function KpiCard({ metric }: { metric: TodayMetric }) {
  const status = kpiStatus(metric.metric_key, metric.value);
  const color = STATUS_COLOR[status];
  const series = useTimeseries({ loinc: metric.loinc });

  const delta = metric.delta_7d;
  const goodUp = higherIsBetter(metric.metric_key);
  // Delta "goodness": improving = green, worsening = warning, flat = muted.
  const deltaTone =
    delta == null || delta === 0
      ? "muted"
      : (delta > 0) === goodUp
        ? "good"
        : "bad";
  const DeltaArrow =
    delta == null
      ? Minus
      : delta > 0
        ? ArrowUpRight
        : delta < 0
          ? ArrowDownRight
          : ArrowRight;

  return (
    <Card className="card-interactive overflow-hidden">
      <CardContent className="p-3">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <StatusIcon status={status} className="size-3.5" />
              <span className="truncate text-xs font-medium text-muted-foreground">
                {metric.display}
              </span>
            </div>
            <div className="mt-1 flex items-baseline gap-1 tabular-nums">
              <span className="text-2xl font-semibold leading-none">
                {formatValueUnit(
                  metric.value,
                  metric.unit === "{steps}" ? null : metric.unit,
                )}
              </span>
            </div>
          </div>
          <span
            className={cn(
              "inline-flex shrink-0 items-center gap-0.5 rounded-md px-1.5 py-0.5 text-micro font-medium tabular-nums",
              deltaTone === "good" && "bg-status-normal/15 text-status-normal",
              deltaTone === "bad" && "bg-status-warning/15 text-status-warning",
              deltaTone === "muted" && "bg-muted text-muted-foreground",
            )}
            aria-label={`7-day change ${formatDelta(delta)}`}
            title="7-day change"
          >
            <DeltaArrow aria-hidden className="size-3" />
            {delta == null ? "—" : Math.abs(delta).toFixed(1)}
          </span>
        </div>

        <div className="mt-2 h-10 w-full">
          {series.isPending ? (
            <Skeleton className="h-full w-full" />
          ) : series.data && series.data.points.length > 0 ? (
            <Sparkline points={series.data.points} color={color} />
          ) : (
            <div className="flex h-full items-center text-micro text-muted-foreground">
              No trend
            </div>
          )}
        </div>

        <div className="mt-1 flex items-center justify-between text-micro text-muted-foreground">
          <span>{metric.is_official ? "Official" : "Derived"}</span>
          <span title={metric.as_of}>{formatRelative(metric.as_of)}</span>
        </div>
      </CardContent>
    </Card>
  );
}

/** Loading placeholder matching the KPI card footprint. */
export function KpiCardSkeleton() {
  return (
    <Card>
      <CardContent className="space-y-2 p-3">
        <Skeleton className="h-3 w-20" />
        <Skeleton className="h-7 w-16" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-2.5 w-24" />
      </CardContent>
    </Card>
  );
}
