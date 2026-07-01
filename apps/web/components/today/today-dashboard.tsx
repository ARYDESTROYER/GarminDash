"use client";

import { RotateCw } from "lucide-react";

import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusIcon } from "@/components/status";
import { useToday } from "@/lib/queries";

import { KpiCard, KpiCardSkeleton } from "@/components/today/kpi-card";
import { LabsStrip } from "@/components/today/labs-strip";
import { ReadinessGauge } from "@/components/today/readiness-gauge";

const KPI_GRID =
  "grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-4";

/** Client orchestrator for the Today page: KPIs + readiness + labs strip. */
export function TodayDashboard() {
  const { data, isPending, isError, refetch } = useToday();

  if (isPending) {
    return <TodaySkeleton />;
  }

  if (isError || !data) {
    return (
      <Card>
        <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
          <StatusIcon status="critical" className="size-6" />
          <div>
            <p className="text-sm font-medium">Couldn&apos;t load today&apos;s snapshot</p>
            <p className="text-sm text-muted-foreground">
              The metrics service is unreachable. Try again in a moment.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void refetch()}
            className="inline-flex items-center gap-1.5 rounded-md border border-border px-3 py-1.5 text-sm hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <RotateCw aria-hidden className="size-3.5" />
            Retry
          </button>
        </CardContent>
      </Card>
    );
  }

  const hasMetrics = data.metrics.length > 0;

  return (
    <div className="space-y-4">
      {/* KPI snapshot cards */}
      {hasMetrics ? (
        <section aria-label="KPI snapshot" className={KPI_GRID}>
          {data.metrics.map((m) => (
            <KpiCard key={m.metric_key} metric={m} />
          ))}
        </section>
      ) : (
        <Card>
          <CardContent className="py-10 text-center text-sm text-muted-foreground">
            No metrics for today yet. Once a sync completes, your KPIs appear
            here.
          </CardContent>
        </Card>
      )}

      {/* Readiness + latest labs */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <ReadinessGauge readiness={data.readiness} />
        <LabsStrip />
      </section>
    </div>
  );
}

function TodaySkeleton() {
  return (
    <div className="space-y-4">
      <section className={KPI_GRID} aria-label="Loading KPI snapshot">
        {Array.from({ length: 8 }).map((_, i) => (
          <KpiCardSkeleton key={i} />
        ))}
      </section>
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Readiness</CardTitle>
          </CardHeader>
          <CardContent className="flex items-center gap-4">
            <Skeleton className="h-36 w-36 rounded-full" />
            <div className="flex-1 space-y-2">
              <Skeleton className="h-6 w-40" />
              <Skeleton className="h-3 w-full" />
              <Skeleton className="h-3 w-3/4" />
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Latest labs</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {Array.from({ length: 5 }).map((_, i) => (
              <Skeleton key={i} className="h-8 w-full" />
            ))}
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
