"use client";

/** Top-of-page KPI stat cards summarizing the sleep window. */

import { Clock, Gauge, Moon, Waves } from "lucide-react";

import { SLEEP_COLORS } from "@/components/charts/theme";
import { Card, CardContent } from "@/components/ui/card";
import { formatDuration } from "@/lib/format";

import type { SleepSummary } from "./use-sleep";

function Stat({
  icon: Icon,
  label,
  value,
  hint,
  accent,
}: {
  icon: typeof Moon;
  label: string;
  value: string;
  hint?: string;
  accent?: string;
}) {
  return (
    <Card>
      <CardContent className="flex items-center gap-3 p-4">
        <span
          aria-hidden
          className="flex size-9 shrink-0 items-center justify-center rounded-md"
          style={{
            backgroundColor: accent
              ? `color-mix(in oklab, ${accent} 18%, transparent)`
              : undefined,
            color: accent,
          }}
        >
          <Icon className="size-4" />
        </span>
        <div className="min-w-0">
          <div className="text-xs text-muted-foreground">{label}</div>
          <div className="truncate text-lg font-semibold tabular-nums leading-tight">
            {value}
          </div>
          {hint ? (
            <div className="truncate text-[11px] text-muted-foreground">
              {hint}
            </div>
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}

export function SleepStatCards({ summary }: { summary: SleepSummary }) {
  const nights = summary.nights.length;
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Stat
        icon={Moon}
        label="Avg sleep"
        value={formatDuration(summary.avgTotal)}
        hint={`over ${nights} nights`}
        accent={SLEEP_COLORS.deep}
      />
      <Stat
        icon={Gauge}
        label="Avg efficiency"
        value={`${summary.avgEfficiency.toFixed(1)}%`}
        hint="time asleep / in bed"
        accent={SLEEP_COLORS.awake}
      />
      <Stat
        icon={Waves}
        label="Avg deep + REM"
        value={formatDuration(summary.avgByStage.deep + summary.avgByStage.rem)}
        hint="restorative stages"
        accent={SLEEP_COLORS.rem}
      />
      <Stat
        icon={Clock}
        label="Regularity"
        value={`${summary.regularityIndex}/100`}
        hint="schedule consistency"
        accent={SLEEP_COLORS.light}
      />
    </div>
  );
}
