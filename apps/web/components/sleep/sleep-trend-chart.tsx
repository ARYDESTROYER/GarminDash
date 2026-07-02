"use client";

/**
 * Sleep efficiency + duration trend (declarative / sparse → Recharts per §9).
 *
 * Stacked stage bars (hours) on the left axis + an efficiency line on the right
 * axis, with a reference band for the 85–100% "good efficiency" zone. Sleep
 * colors come from the shared --sleep-* tokens.
 */

import * as React from "react";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { SLEEP_COLORS, rechartsTheme, AXIS_TICK_STYLE } from "@/components/charts/theme";
import { useChartTheme } from "@/components/charts/use-chart-theme";
import { formatDate } from "@/lib/format";

import type { SleepNight } from "./use-sleep";

interface Row {
  date: string;
  label: string;
  deep: number;
  light: number;
  rem: number;
  efficiency: number;
}

const secToHours = (s: number) => Number((s / 3600).toFixed(2));

interface TooltipEntry {
  name?: string;
  value?: number | string;
  color?: string;
  dataKey?: string | number;
}

function ChartTooltip({
  active,
  payload,
  label,
  theme,
}: {
  active?: boolean;
  payload?: TooltipEntry[];
  label?: string;
  theme: ReturnType<typeof rechartsTheme>;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div
      className="rounded-md border px-2.5 py-1.5 text-xs shadow-md"
      style={{
        backgroundColor: theme.tooltipBg,
        borderColor: theme.tooltipBorder,
        color: theme.tooltipText,
      }}
    >
      <div className="mb-1 font-medium">{label}</div>
      {payload.map((entry) => (
        <div
          key={String(entry.dataKey)}
          className="flex items-center justify-between gap-3 tabular-nums"
        >
          <span className="flex items-center gap-1.5">
            <span
              aria-hidden
              className="inline-block size-2 rounded-[2px]"
              style={{ backgroundColor: entry.color }}
            />
            {entry.name}
          </span>
          <span>
            {entry.dataKey === "efficiency"
              ? `${Number(entry.value).toFixed(1)}%`
              : `${Number(entry.value).toFixed(1)} h`}
          </span>
        </div>
      ))}
    </div>
  );
}

export function SleepTrendChart({ nights }: { nights: SleepNight[] }) {
  const theme = useChartTheme(); // re-reads CSS vars on theme change
  const data: Row[] = React.useMemo(
    () =>
      nights.map((n) => ({
        date: n.date,
        label: formatDate(n.date).replace(/,.*/, ""),
        deep: secToHours(n.deep),
        light: secToHours(n.light),
        rem: secToHours(n.rem),
        efficiency: n.efficiency,
      })),
    [nights],
  );

  return (
    <div className="h-64 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart
          data={data}
          margin={{ top: 8, right: 8, bottom: 0, left: -8 }}
        >
          <CartesianGrid stroke={theme.grid} strokeDasharray="2 4" vertical={false} />
          <XAxis
            dataKey="label"
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            tickLine={false}
            axisLine={{ stroke: theme.grid }}
            interval="preserveStartEnd"
            minTickGap={16}
          />
          <YAxis
            yAxisId="hours"
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            tickLine={false}
            axisLine={false}
            width={32}
            unit="h"
          />
          <YAxis
            yAxisId="eff"
            orientation="right"
            domain={[60, 100]}
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            tickLine={false}
            axisLine={false}
            width={34}
            unit="%"
          />
          <ReferenceArea
            yAxisId="eff"
            y1={85}
            y2={100}
            fill={SLEEP_COLORS.deep}
            fillOpacity={0.06}
          />
          <Tooltip
            cursor={{ fill: "rgba(255,255,255,0.04)" }}
            content={<ChartTooltip theme={theme} />}
          />
          <Bar
            yAxisId="hours"
            dataKey="deep"
            name="Deep"
            stackId="stage"
            fill={SLEEP_COLORS.deep}
            radius={[0, 0, 0, 0]}
            maxBarSize={22}
          />
          <Bar
            yAxisId="hours"
            dataKey="light"
            name="Light"
            stackId="stage"
            fill={SLEEP_COLORS.light}
            maxBarSize={22}
          />
          <Bar
            yAxisId="hours"
            dataKey="rem"
            name="REM"
            stackId="stage"
            fill={SLEEP_COLORS.rem}
            radius={[2, 2, 0, 0]}
            maxBarSize={22}
          />
          <Line
            yAxisId="eff"
            type="monotone"
            dataKey="efficiency"
            name="Efficiency"
            stroke={SLEEP_COLORS.awake}
            strokeWidth={2}
            dot={{ r: 2, fill: SLEEP_COLORS.awake }}
            activeDot={{ r: 4 }}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
