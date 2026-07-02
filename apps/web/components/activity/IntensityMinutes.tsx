"use client";

/**
 * Intensity minutes (Recharts stacked bar). Moderate + vigorous minutes per day
 * for the trailing two weeks. Vigorous is stacked on top of moderate; the WHO
 * moderate-equivalent guideline (150 min/week ≈ ~21 min/day) is drawn as a
 * dashed reference line as an at-a-glance target.
 */

import * as React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { AXIS_TICK_STYLE, rechartsTheme } from "@/components/charts/theme";
import { useChartTheme } from "@/components/charts/use-chart-theme";
import { formatDate } from "@/lib/format";
import type { DailyPoint } from "@/components/activity/useActivityData";

const MODERATE_COLOR = "#56b4e9"; // sky blue
const VIGOROUS_COLOR = "#0072b2"; // blue
const DAILY_GOAL = 150 / 7; // WHO 150 moderate-equiv min/week

interface Row {
  ms: number;
  moderate: number;
  vigorous: number;
}

function ChartTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: Array<{ payload: Row }>;
}) {
  if (!active || !payload?.length) return null;
  const row = payload[0]!.payload;
  const theme = rechartsTheme();
  const equiv = row.moderate + row.vigorous * 2;
  return (
    <div
      className="rounded-md border px-2.5 py-1.5 text-xs shadow-md"
      style={{
        background: theme.tooltipBg,
        borderColor: theme.tooltipBorder,
        color: theme.tooltipText,
      }}
    >
      <div className="mb-1 font-medium">{formatDate(row.ms)}</div>
      <div className="flex items-center gap-2 tabular-nums">
        <span style={{ color: VIGOROUS_COLOR }}>Vigorous</span>
        <span>{row.vigorous} min</span>
      </div>
      <div className="flex items-center gap-2 tabular-nums">
        <span style={{ color: MODERATE_COLOR }}>Moderate</span>
        <span>{row.moderate} min</span>
      </div>
      <div className="mt-1 text-muted-foreground tabular-nums">
        {equiv} mod-equiv min
      </div>
    </div>
  );
}

export function IntensityMinutes({ daily }: { daily: DailyPoint[] }) {
  const theme = useChartTheme(); // re-reads CSS vars on theme change
  const rows: Row[] = daily.slice(-14).map((d) => ({
    ms: d.ms,
    moderate: d.moderate,
    vigorous: d.vigorous,
  }));

  return (
    <div className="h-[240px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 4, left: -16 }}>
          <CartesianGrid stroke={theme.grid} strokeDasharray="3 3" vertical={false} />
          <ReferenceLine
            y={DAILY_GOAL}
            stroke="#e69f00"
            strokeDasharray="4 4"
            strokeOpacity={0.8}
            label={{
              value: "Daily goal",
              position: "right",
              style: { fill: "#e69f00", fontSize: 10 },
            }}
          />
          <XAxis
            dataKey="ms"
            type="number"
            domain={["dataMin", "dataMax"]}
            scale="time"
            tickFormatter={(v: number) => formatDate(v)}
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            stroke={theme.axis}
            minTickGap={32}
          />
          <YAxis
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            stroke={theme.axis}
            width={40}
            label={{
              value: "min",
              angle: -90,
              position: "insideLeft",
              style: { fill: theme.axis, fontSize: 11 },
            }}
          />
          <Tooltip content={<ChartTooltip />} cursor={{ fill: theme.grid, fillOpacity: 0.3 }} />
          <Legend
            wrapperStyle={{ fontSize: 11 }}
            iconType="square"
            formatter={(v) => <span style={{ color: theme.axis }}>{v}</span>}
          />
          <Bar
            dataKey="moderate"
            stackId="i"
            name="Moderate"
            fill={MODERATE_COLOR}
            isAnimationActive={false}
          />
          <Bar
            dataKey="vigorous"
            stackId="i"
            name="Vigorous"
            fill={VIGOROUS_COLOR}
            radius={[2, 2, 0, 0]}
            isAnimationActive={false}
          />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
