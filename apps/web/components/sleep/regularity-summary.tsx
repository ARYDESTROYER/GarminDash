"use client";

/**
 * Timing-consistency / regularity summary. The regularity index carries a
 * StatusBadge (color + icon + text) — never color alone (WCAG 1.4.1).
 */

import { Bed, Sunrise } from "lucide-react";

import { StatusBadge } from "@/components/status";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

import { formatClock, type SleepSummary } from "./use-sleep";

function ScheduleRow({
  icon: Icon,
  label,
  time,
  variability,
}: {
  icon: typeof Bed;
  label: string;
  time: string;
  variability: number;
}) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span className="flex items-center gap-2 text-sm text-muted-foreground">
        <Icon aria-hidden className="size-4" />
        {label}
      </span>
      <span className="flex items-baseline gap-2 tabular-nums">
        <span className="text-sm font-medium">{time}</span>
        <span className="text-xs text-muted-foreground">
          ±{Math.round(variability)}m
        </span>
      </span>
    </div>
  );
}

export function RegularitySummary({ summary }: { summary: SleepSummary }) {
  const { regularityIndex, regularityLevel } = summary;
  const description =
    regularityLevel === "normal"
      ? "Consistent sleep schedule"
      : regularityLevel === "warning"
        ? "Somewhat variable schedule"
        : "Irregular sleep schedule";

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>Regularity &amp; timing</CardTitle>
        <StatusBadge
          status={regularityLevel}
          label={description}
          variant="soft"
        />
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-end gap-2">
          <span className="text-3xl font-semibold tabular-nums leading-none">
            {regularityIndex}
          </span>
          <span className="pb-0.5 text-sm text-muted-foreground">
            / 100 regularity index
          </span>
        </div>
        <div
          className="h-1.5 w-full overflow-hidden rounded-full bg-muted"
          role="progressbar"
          aria-valuenow={regularityIndex}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Sleep regularity index"
        >
          <div
            className="h-full rounded-full bg-status-normal"
            style={{ width: `${regularityIndex}%` }}
          />
        </div>
        <div className="space-y-2 border-t border-border pt-3">
          <ScheduleRow
            icon={Bed}
            label="Typical bedtime"
            time={formatClock(summary.medianBedtimeMin)}
            variability={summary.bedtimeStdMin}
          />
          <ScheduleRow
            icon={Sunrise}
            label="Typical wake"
            time={formatClock(summary.medianWakeMin)}
            variability={summary.wakeStdMin}
          />
        </div>
      </CardContent>
    </Card>
  );
}
