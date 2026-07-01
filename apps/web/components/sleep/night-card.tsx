"use client";

/**
 * Per-night detail card: mini stage band, stage breakdown, efficiency status.
 */

import { Moon } from "lucide-react";

import { SLEEP_COLORS } from "@/components/charts/theme";
import { StatusBadge } from "@/components/status";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { formatDate, formatDuration } from "@/lib/format";
import type { StatusLevel } from "@/lib/types";

import { formatClock, type SleepNight } from "./use-sleep";

const STAGES = [
  { key: "deep", label: "Deep", color: SLEEP_COLORS.deep },
  { key: "rem", label: "REM", color: SLEEP_COLORS.rem },
  { key: "light", label: "Light", color: SLEEP_COLORS.light },
  { key: "awake", label: "Awake", color: SLEEP_COLORS.awake },
] as const;

function efficiencyStatus(eff: number): { level: StatusLevel; label: string } {
  if (eff >= 90) return { level: "normal", label: `${eff.toFixed(0)}% efficient` };
  if (eff >= 80) return { level: "warning", label: `${eff.toFixed(0)}% efficient` };
  return { level: "critical", label: `${eff.toFixed(0)}% efficient` };
}

export function NightCard({ night }: { night: SleepNight }) {
  const eff = efficiencyStatus(night.efficiency);
  const inBed = night.inBed || 1;
  return (
    <Card>
      <CardHeader className="flex-row items-start justify-between space-y-0 pb-2">
        <div className="space-y-0.5">
          <div className="flex items-center gap-1.5 text-sm font-medium">
            <Moon aria-hidden className="size-3.5 text-muted-foreground" />
            {formatDate(night.date)}
          </div>
          <div className="text-xs tabular-nums text-muted-foreground">
            {formatClock(night.bedtimeMin)} → {formatClock(night.wakeMin)}
          </div>
        </div>
        <StatusBadge status={eff.level} label={eff.label} variant="soft" />
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex items-baseline gap-1.5">
          <span className="text-2xl font-semibold tabular-nums leading-none">
            {formatDuration(night.total)}
          </span>
          <span className="text-xs text-muted-foreground">asleep</span>
        </div>
        <div className="flex h-2 w-full overflow-hidden rounded-full">
          {STAGES.map((s) => {
            const pct = (night[s.key] / inBed) * 100;
            if (pct <= 0) return null;
            return (
              <div
                key={s.key}
                className="h-full"
                style={{ width: `${pct}%`, backgroundColor: s.color }}
              />
            );
          })}
        </div>
        <dl className="grid grid-cols-4 gap-2 text-center">
          {STAGES.map((s) => (
            <div key={s.key} className="space-y-0.5">
              <dt className="flex items-center justify-center gap-1 text-[10px] uppercase tracking-wide text-muted-foreground">
                <span
                  aria-hidden
                  className="inline-block size-1.5 rounded-full"
                  style={{ backgroundColor: s.color }}
                />
                {s.label}
              </dt>
              <dd className="text-xs font-medium tabular-nums">
                {formatDuration(night[s.key])}
              </dd>
            </div>
          ))}
        </dl>
      </CardContent>
    </Card>
  );
}
