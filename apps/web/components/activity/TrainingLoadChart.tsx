"use client";

/**
 * Training load + ACWR trend (Recharts — the declarative/sparse engine per
 * ARCHITECTURE §9). Daily training load as bars on the left axis; the
 * acute:chronic workload ratio as a line on the right axis, with the 0.8–1.3
 * "sweet spot" drawn as a shaded ReferenceArea (ifOverflow='extendDomain', and
 * placed BEFORE the series so it sits behind them).
 */

import * as React from "react";
import {
  Bar,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  AXIS_TICK_STYLE,
  rechartsTheme,
  SERIES_COLORS,
} from "@/components/charts/theme";
import { useChartTheme } from "@/components/charts/use-chart-theme";
import { formatDate } from "@/lib/format";
import {
  ACWR_HIGH,
  ACWR_LOW,
  type DailyPoint,
} from "@/components/activity/useActivityData";

const LOAD_COLOR = SERIES_COLORS[2]; // green
const ACWR_COLOR = SERIES_COLORS[5]; // vermillion
const BAND_COLOR = "#009e73"; // status-normal (sweet spot)

interface Row {
  ms: number;
  load: number;
  acwr: number | null;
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
  const inBand =
    row.acwr != null && row.acwr >= ACWR_LOW && row.acwr <= ACWR_HIGH;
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
        <span style={{ color: LOAD_COLOR }}>Load</span>
        <span>{row.load}</span>
      </div>
      <div className="flex items-center gap-2 tabular-nums">
        <span style={{ color: ACWR_COLOR }}>ACWR</span>
        <span>{row.acwr != null ? row.acwr.toFixed(2) : "—"}</span>
        {row.acwr != null ? (
          <span
            className="ml-1"
            style={{ color: inBand ? BAND_COLOR : "#e69f00" }}
          >
            {inBand ? "in band" : "out of band"}
          </span>
        ) : null}
      </div>
    </div>
  );
}

export function TrainingLoadChart({ daily }: { daily: DailyPoint[] }) {
  const theme = useChartTheme(); // re-reads CSS vars on theme change
  const rows: Row[] = daily.map((d) => ({
    ms: d.ms,
    load: d.load,
    acwr: d.acwr,
  }));

  return (
    <div className="h-[300px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart
          data={rows}
          margin={{ top: 8, right: 8, bottom: 4, left: -12 }}
        >
          <CartesianGrid stroke={theme.grid} strokeDasharray="3 3" vertical={false} />
          {/* Sweet-spot band FIRST so it renders behind the series. */}
          <ReferenceArea
            yAxisId="acwr"
            y1={ACWR_LOW}
            y2={ACWR_HIGH}
            ifOverflow="extendDomain"
            fill={BAND_COLOR}
            fillOpacity={0.12}
            stroke={BAND_COLOR}
            strokeOpacity={0.35}
            strokeDasharray="2 2"
          />
          <ReferenceLine
            yAxisId="acwr"
            y={1}
            stroke={theme.axis}
            strokeOpacity={0.4}
            strokeDasharray="4 4"
          />
          <XAxis
            dataKey="ms"
            type="number"
            domain={["dataMin", "dataMax"]}
            scale="time"
            tickFormatter={(v: number) => formatDate(v)}
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            stroke={theme.axis}
            minTickGap={48}
          />
          <YAxis
            yAxisId="load"
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            stroke={theme.axis}
            width={44}
            label={{
              value: "Load",
              angle: -90,
              position: "insideLeft",
              style: { fill: theme.axis, fontSize: 11 },
            }}
          />
          <YAxis
            yAxisId="acwr"
            orientation="right"
            domain={[0, 2]}
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            stroke={theme.axis}
            width={36}
          />
          <Tooltip content={<ChartTooltip />} />
          <Bar
            yAxisId="load"
            dataKey="load"
            fill={LOAD_COLOR}
            fillOpacity={0.55}
            radius={[2, 2, 0, 0]}
            isAnimationActive={false}
          />
          <Line
            yAxisId="acwr"
            type="monotone"
            dataKey="acwr"
            stroke={ACWR_COLOR}
            strokeWidth={2}
            dot={false}
            connectNulls
            isAnimationActive={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
