"use client";

/**
 * Sleep page client view. Owns the data fetch (useSleep) and renders every
 * state: loading (Skeleton), error, empty, and the full dashboard.
 */

import { AlertTriangle, MoonStar } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import { NightCard } from "./night-card";
import { RegularitySummary } from "./regularity-summary";
import {
  NightCardsSkeleton,
  SleepChartSkeleton,
  SleepPanelSkeleton,
  SleepStatsSkeleton,
} from "./skeletons";
import { SleepStageBand, SleepStageLegend } from "./sleep-stage-band";
import { SleepTrendChart } from "./sleep-trend-chart";
import { SleepStatCards } from "./stat-cards";
import { useSleep } from "./use-sleep";

const NIGHTS_ON_STAGE_BAND = 10;
const DETAIL_NIGHTS = 4;

function ErrorState({ message }: { message: string }) {
  return (
    <Card className="border-status-critical/40">
      <CardContent className="flex items-start gap-3 p-6">
        <AlertTriangle
          aria-hidden
          className="mt-0.5 size-5 shrink-0 text-status-critical"
        />
        <div className="space-y-1">
          <p className="text-sm font-medium">Couldn&apos;t load sleep data</p>
          <p className="text-sm text-muted-foreground">{message}</p>
        </div>
      </CardContent>
    </Card>
  );
}

function EmptyState() {
  return (
    <Card>
      <CardContent className="flex flex-col items-center justify-center gap-2 py-12 text-center">
        <MoonStar aria-hidden className="size-6 text-muted-foreground" />
        <p className="text-sm font-medium">No sleep nights recorded</p>
        <p className="max-w-sm text-sm text-muted-foreground">
          Wear your device to bed and sync to see stage breakdowns, efficiency
          trends, and your sleep-schedule regularity here.
        </p>
      </CardContent>
    </Card>
  );
}

export function SleepView() {
  const { data, isLoading, isError, error } = useSleep();

  const header = (
    <PageHeader
      title="Sleep"
      description="Sleep stages, efficiency trend, and schedule regularity over the last 2 weeks."
    />
  );

  if (isLoading) {
    return (
      <div className="space-y-4">
        {header}
        <SleepStatsSkeleton />
        <div className="grid gap-4 lg:grid-cols-3">
          <SleepPanelSkeleton />
          <div className="lg:col-span-2">
            <SleepChartSkeleton />
          </div>
        </div>
        <NightCardsSkeleton />
      </div>
    );
  }

  if (isError) {
    return (
      <div className="space-y-4">
        {header}
        <ErrorState
          message={error instanceof Error ? error.message : "Unknown error."}
        />
      </div>
    );
  }

  if (!data || data.nights.length === 0) {
    return (
      <div className="space-y-4">
        {header}
        <EmptyState />
      </div>
    );
  }

  const detailNights = [...data.nights].slice(-DETAIL_NIGHTS).reverse();
  const bandNights = data.nights.slice(-NIGHTS_ON_STAGE_BAND);

  return (
    <div className="space-y-4">
      {header}

      <SleepStatCards summary={data} />

      <div className="grid gap-4 lg:grid-cols-3">
        <RegularitySummary summary={data} />

        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Duration &amp; efficiency trend</CardTitle>
          </CardHeader>
          <CardContent>
            <SleepTrendChart nights={data.nights} />
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex-row items-center justify-between gap-3 space-y-0">
          <CardTitle>Stage timeline</CardTitle>
          <SleepStageLegend />
        </CardHeader>
        <CardContent>
          <SleepStageBand nights={bandNights} />
        </CardContent>
      </Card>

      <div className="space-y-2">
        <h2 className="text-sm font-semibold tracking-tight text-muted-foreground">
          Recent nights
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {detailNights.map((night) => (
            <NightCard key={night.date} night={night} />
          ))}
        </div>
      </div>
    </div>
  );
}
