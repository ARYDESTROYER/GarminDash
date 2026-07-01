"use client";

/**
 * Client orchestrator for the Activity page. Owns the query lifecycle and the
 * loading / empty / error states, then composes the four visualisations:
 * steps calendar heatmap, dense daily streams (uPlot), training load + ACWR
 * (Recharts, sweet-spot band), and intensity minutes (Recharts).
 */

import { AlertTriangle, RefreshCw } from "lucide-react";

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/status";
import { ActivityKpis } from "@/components/activity/ActivityKpis";
import { DailyStreams } from "@/components/activity/DailyStreams";
import { IntensityMinutes } from "@/components/activity/IntensityMinutes";
import { StepsHeatmap } from "@/components/activity/StepsHeatmap";
import { TrainingLoadChart } from "@/components/activity/TrainingLoadChart";
import { useActivityData } from "@/components/activity/useActivityData";

function LoadingState() {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-[104px]" />
        ))}
      </div>
      <Skeleton className="h-[180px]" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-[360px]" />
        <Skeleton className="h-[360px]" />
      </div>
      <Skeleton className="h-[320px]" />
    </div>
  );
}

function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <Card>
      <CardContent className="flex flex-col items-center gap-3 py-12 text-center">
        <StatusBadge status="critical" label="Failed to load" />
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <AlertTriangle aria-hidden className="size-4 text-status-critical" />
          {message}
        </div>
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw aria-hidden className="size-4" />
          Retry
        </Button>
      </CardContent>
    </Card>
  );
}

function EmptyState() {
  return (
    <Card>
      <CardContent className="flex flex-col items-center gap-2 py-12 text-center">
        <StatusBadge status="info" label="No activity data" />
        <p className="text-sm text-muted-foreground">
          No step or activity samples were found for this window.
        </p>
      </CardContent>
    </Card>
  );
}

export function ActivityContent() {
  const { data, isLoading, isError, error, refetch } = useActivityData();

  if (isLoading) return <LoadingState />;
  if (isError) {
    return (
      <ErrorState
        message={error instanceof Error ? error.message : "Unknown error"}
        onRetry={() => void refetch()}
      />
    );
  }
  if (!data || data.daily.length === 0) return <EmptyState />;

  const { daily, summary } = data;

  return (
    <div className="space-y-4">
      <ActivityKpis summary={summary} />

      <Card>
        <CardHeader>
          <CardTitle>Steps calendar</CardTitle>
          <CardDescription>
            Daily steps over the last 90 days, bucketed by your own quantiles.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <StepsHeatmap daily={daily} />
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Training load &amp; ACWR</CardTitle>
            <CardDescription>
              Daily load (bars) vs acute:chronic workload ratio (line). Shaded
              band is the 0.8–1.3 sweet spot.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <TrainingLoadChart daily={daily} />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Intensity minutes</CardTitle>
            <CardDescription>
              Moderate vs vigorous minutes for the trailing two weeks.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <IntensityMinutes daily={daily} />
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Daily activity streams</CardTitle>
          <CardDescription>
            Dense per-day streams with synced cursors.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <DailyStreams />
        </CardContent>
      </Card>
    </div>
  );
}
