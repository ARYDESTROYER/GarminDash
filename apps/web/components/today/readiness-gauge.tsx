"use client";

import { Minus, TrendingDown, TrendingUp } from "lucide-react";
import {
  PolarAngleAxis,
  RadialBar,
  RadialBarChart,
  ResponsiveContainer,
} from "recharts";

import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { StatusBadge, STATUS_COLOR } from "@/components/status";
import { SERIES_COLORS } from "@/components/charts/theme";
import { cn } from "@/lib/utils";
import { formatRelative } from "@/lib/format";
import type { Readiness } from "@/lib/types";

const CONTRIB_COLORS: Record<string, string> = {
  sleep: SERIES_COLORS[0], // blue
  hrv: SERIES_COLORS[2], // green
  stress: SERIES_COLORS[1], // orange
};

/** Recharts RadialBar readiness gauge + stacked contribution bar. */
export function ReadinessGauge({ readiness }: { readiness: Readiness }) {
  const { score, baseline, delta, level, contributions } = readiness;
  const color = STATUS_COLOR[level];

  const DeltaIcon = delta > 0 ? TrendingUp : delta < 0 ? TrendingDown : Minus;
  const deltaTone =
    delta > 0 ? "text-status-normal" : delta < 0 ? "text-status-critical" : "text-muted-foreground";

  const gaugeData = [{ name: "readiness", value: score, fill: color }];

  return (
    <Card className="flex flex-col">
      <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle>Readiness</CardTitle>
        <StatusBadge status={level} variant="soft" />
      </CardHeader>
      <CardContent className="flex flex-1 flex-col gap-4">
        <div className="flex items-center gap-4">
          <div className="relative h-36 w-36 shrink-0">
            <ResponsiveContainer width="100%" height="100%">
              <RadialBarChart
                innerRadius="72%"
                outerRadius="100%"
                barSize={12}
                data={gaugeData}
                startAngle={90}
                endAngle={-270}
              >
                <PolarAngleAxis
                  type="number"
                  domain={[0, 100]}
                  angleAxisId={0}
                  tick={false}
                />
                {/* Baseline reference as a low-opacity full-track ring. */}
                <RadialBar
                  background={{ fill: "var(--muted)" }}
                  dataKey="value"
                  cornerRadius={8}
                  isAnimationActive={false}
                />
              </RadialBarChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <span className="text-3xl font-bold leading-none tabular-nums">
                {Math.round(score)}
              </span>
              <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
                / 100
              </span>
            </div>
          </div>

          <div className="min-w-0 space-y-2">
            <div
              className={cn(
                "inline-flex items-center gap-1 rounded-md bg-muted px-2 py-1 text-xs font-medium tabular-nums",
                deltaTone,
              )}
              title="Change vs rolling baseline"
            >
              <DeltaIcon aria-hidden className="size-3.5" />
              {delta > 0 ? "+" : ""}
              {delta} vs baseline {baseline}
            </div>
            <p className="text-xs text-muted-foreground">
              Composite of sleep, HRV, and stress recovery. Updated{" "}
              {formatRelative(readiness.as_of)}.
            </p>
          </div>
        </div>

        {/* Horizontal stacked contribution bar (sleep / HRV / stress). */}
        <div className="space-y-2">
          <div className="flex h-3 w-full overflow-hidden rounded-full bg-muted">
            {contributions.map((c) => (
              <div
                key={c.key}
                className="h-full"
                style={{
                  width: `${c.weight * 100}%`,
                  backgroundColor: CONTRIB_COLORS[c.key] ?? "var(--primary)",
                  opacity: 0.35 + (c.value / 100) * 0.65,
                }}
                title={`${c.label}: ${c.value}/100 (weight ${Math.round(
                  c.weight * 100,
                )}%)`}
              />
            ))}
          </div>
          <ul className="flex flex-wrap gap-x-4 gap-y-1">
            {contributions.map((c) => (
              <li
                key={c.key}
                className="flex items-center gap-1.5 text-xs text-muted-foreground"
              >
                <span
                  aria-hidden
                  className="size-2.5 rounded-[3px]"
                  style={{ backgroundColor: CONTRIB_COLORS[c.key] ?? "var(--primary)" }}
                />
                <span className="text-foreground">{c.label}</span>
                <span className="tabular-nums">{c.value}</span>
              </li>
            ))}
          </ul>
        </div>
      </CardContent>
    </Card>
  );
}
