"use client";

/**
 * Headline KPI strip for the Activity page. Each card carries a StatusBadge
 * (color + icon + text) so status is never conveyed by color alone.
 */

import { Footprints, Flame, Activity as ActivityIcon, TrendingUp } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { StatusBadge } from "@/components/status";
import { formatCompact } from "@/lib/format";
import type { StatusLevel } from "@/lib/types";
import {
  ACWR_HIGH,
  ACWR_LOW,
  type ActivitySummary,
} from "@/components/activity/useActivityData";

interface Kpi {
  icon: typeof Footprints;
  label: string;
  value: string;
  sub: string;
  status: StatusLevel;
  statusLabel: string;
}

function buildKpis(s: ActivitySummary): Kpi[] {
  const acwrStatus: StatusLevel =
    s.acwrInBand == null
      ? "info"
      : s.acwrInBand
        ? "normal"
        : s.latestAcwr != null && s.latestAcwr > ACWR_HIGH + 0.2
          ? "critical"
          : "warning";

  const intensityStatus: StatusLevel =
    s.weeklyIntensity >= s.intensityGoal
      ? "normal"
      : s.weeklyIntensity >= s.intensityGoal * 0.6
        ? "warning"
        : "critical";

  return [
    {
      icon: Footprints,
      label: "Steps (7d)",
      value: formatCompact(s.weeklySteps),
      sub: `${formatCompact(Math.round(s.weeklySteps / 7))}/day avg`,
      status: s.weeklySteps >= 7 * 8000 ? "normal" : "warning",
      statusLabel: s.weeklySteps >= 7 * 8000 ? "On track" : "Below target",
    },
    {
      icon: Flame,
      label: "Intensity (7d)",
      value: `${s.weeklyIntensity} min`,
      sub: `goal ${s.intensityGoal} mod-equiv min`,
      status: intensityStatus,
      statusLabel:
        intensityStatus === "normal"
          ? "Goal met"
          : intensityStatus === "warning"
            ? "Approaching"
            : "Under goal",
    },
    {
      icon: TrendingUp,
      label: "ACWR",
      value: s.latestAcwr != null ? s.latestAcwr.toFixed(2) : "—",
      sub: `sweet spot ${ACWR_LOW}–${ACWR_HIGH}`,
      status: acwrStatus,
      statusLabel:
        s.acwrInBand == null
          ? "Warming up"
          : s.acwrInBand
            ? "In sweet spot"
            : "Out of band",
    },
    {
      icon: ActivityIcon,
      label: "Active streak",
      value: `${s.streak} d`,
      sub: "≥ 5,000 steps/day",
      status: s.streak >= 7 ? "normal" : s.streak >= 3 ? "warning" : "info",
      statusLabel: s.streak >= 7 ? "Strong" : s.streak >= 3 ? "Building" : "New",
    },
  ];
}

export function ActivityKpis({ summary }: { summary: ActivitySummary }) {
  const kpis = buildKpis(summary);
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {kpis.map((k) => {
        const Icon = k.icon;
        return (
          <Card key={k.label}>
            <CardContent className="p-4">
              <div className="flex items-start justify-between">
                <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                  <Icon aria-hidden className="size-3.5" />
                  {k.label}
                </div>
                <StatusBadge
                  status={k.status}
                  label={k.statusLabel}
                  variant="soft"
                />
              </div>
              <div className="mt-2 text-2xl font-semibold tabular-nums">
                {k.value}
              </div>
              <div className="mt-0.5 text-xs text-muted-foreground">{k.sub}</div>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
