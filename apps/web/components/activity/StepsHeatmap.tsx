"use client";

/**
 * Lightweight, dependency-free calendar heatmap for daily steps.
 *
 * - Buckets days into 5 intensity levels using the user's OWN step quantiles
 *   (quantileThresholds) rather than fixed cutoffs, so the scale adapts.
 * - CVD-safe: a single-hue viridis-ish blue ramp (perceptually ordered) plus a
 *   text/aria non-color channel on every cell (exact steps + date in the
 *   tooltip and aria-label) per WCAG 1.4.1.
 * - Accessible: each populated cell is a focusable button with a Radix tooltip;
 *   the whole grid is a labelled group.
 */

import * as React from "react";

import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { formatCompact, formatDate } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { DailyPoint } from "@/components/activity/useActivityData";
import { quantileThresholds } from "@/components/activity/useActivityData";

const MS_PER_DAY = 86_400_000;

/** Perceptually-ordered blue ramp (empty -> highest quintile). Level 0 = muted. */
const LEVEL_CLASS = [
  "bg-muted",
  "bg-[#0b3a5c]",
  "bg-[#12557f]",
  "bg-[#1f77b4]",
  "bg-[#56b4e9]",
  "bg-[#9ed2f2]",
] as const;

const DOW_LABELS = ["", "Mon", "", "Wed", "", "Fri", ""];

function levelFor(steps: number, thresholds: number[]): number {
  if (steps <= 0) return 0;
  let level = 1;
  for (const t of thresholds) {
    if (steps > t) level++;
  }
  return Math.min(level, 5);
}

interface Cell {
  point: DailyPoint | null;
  level: number;
}

export function StepsHeatmap({ daily }: { daily: DailyPoint[] }) {
  const { weeks, monthLabels } = React.useMemo(() => {
    if (daily.length === 0) {
      return { weeks: [] as Cell[][], monthLabels: [] as (string | null)[] };
    }
    const thresholds = quantileThresholds(daily.map((d) => d.steps));
    const byDate = new Map(daily.map((d) => [d.date, d]));

    // Pad the start back to the previous Monday so weeks align to columns.
    const first = new Date(`${daily[0]!.date}T00:00:00Z`);
    const firstDow = (first.getUTCDay() + 6) % 7; // 0 = Monday
    const gridStart = first.getTime() - firstDow * MS_PER_DAY;
    const last = new Date(`${daily[daily.length - 1]!.date}T00:00:00Z`).getTime();
    const totalDays = Math.round((last - gridStart) / MS_PER_DAY) + 1;
    const numWeeks = Math.ceil(totalDays / 7);

    const cols: Cell[][] = [];
    const labels: (string | null)[] = [];
    for (let w = 0; w < numWeeks; w++) {
      const col: Cell[] = [];
      let monthLabel: string | null = null;
      for (let d = 0; d < 7; d++) {
        const ms = gridStart + (w * 7 + d) * MS_PER_DAY;
        const iso = new Date(ms).toISOString().slice(0, 10);
        const point = byDate.get(iso) ?? null;
        col.push({
          point,
          level: point ? levelFor(point.steps, thresholds) : 0,
        });
        const dt = new Date(ms);
        if (dt.getUTCDate() <= 7 && d === 0) {
          monthLabel = dt.toLocaleString("en-US", {
            month: "short",
            timeZone: "UTC",
          });
        }
      }
      cols.push(col);
      labels.push(monthLabel);
    }
    return { weeks: cols, monthLabels: labels };
  }, [daily]);

  if (weeks.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">No step data available.</p>
    );
  }

  return (
    <TooltipProvider delayDuration={100}>
      <div
        role="group"
        aria-label="Daily steps calendar heatmap"
        className="w-full overflow-x-auto"
      >
        <div className="flex gap-2">
          {/* Weekday axis */}
          <div className="flex flex-col gap-[3px] pt-[18px] text-[10px] text-muted-foreground">
            {DOW_LABELS.map((label, i) => (
              <div key={i} className="flex h-3 items-center leading-none">
                {label}
              </div>
            ))}
          </div>

          <div className="flex flex-col gap-1">
            {/* Month axis */}
            <div className="flex gap-[3px]">
              {monthLabels.map((label, i) => (
                <div
                  key={i}
                  className="h-3 w-3 text-[10px] leading-none text-muted-foreground"
                >
                  {label ?? ""}
                </div>
              ))}
            </div>

            {/* Week columns */}
            <div className="flex gap-[3px]">
              {weeks.map((col, wi) => (
                <div key={wi} className="flex flex-col gap-[3px]">
                  {col.map((cell, di) => {
                    if (!cell.point) {
                      return (
                        <div
                          key={di}
                          aria-hidden
                          className="size-3 rounded-[2px] bg-transparent"
                        />
                      );
                    }
                    const { steps, date } = cell.point;
                    const label = `${formatDate(date)}: ${steps.toLocaleString(
                      "en-US",
                    )} steps`;
                    return (
                      <Tooltip key={di}>
                        <TooltipTrigger asChild>
                          <button
                            type="button"
                            aria-label={label}
                            className={cn(
                              "size-3 rounded-[2px] outline-none ring-offset-2 ring-offset-background focus-visible:ring-2 focus-visible:ring-ring",
                              LEVEL_CLASS[cell.level],
                            )}
                          />
                        </TooltipTrigger>
                        <TooltipContent>
                          <div className="font-medium tabular-nums">
                            {steps.toLocaleString("en-US")} steps
                          </div>
                          <div className="text-muted-foreground">
                            {formatDate(date)}
                          </div>
                        </TooltipContent>
                      </Tooltip>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Legend */}
        <div className="mt-3 flex items-center gap-1.5 pl-8 text-[11px] text-muted-foreground">
          <span>Fewer</span>
          {LEVEL_CLASS.map((c, i) => (
            <span key={i} className={cn("size-3 rounded-[2px]", c)} />
          ))}
          <span>More</span>
          <span className="ml-auto tabular-nums">
            {formatCompact(
              Math.max(...daily.map((d) => d.steps)),
            )}{" "}
            peak
          </span>
        </div>
      </div>
    </TooltipProvider>
  );
}
