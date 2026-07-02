"use client";

/**
 * Scatter of aligned (X, Y) daily observations with an OLS regression line
 * drawn as a two-point ReferenceLine segment (Recharts — the declarative /
 * sparse chart engine per the build spec). Client-only.
 */

import {
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";

import {
  AXIS_TICK_STYLE,
  rechartsTheme,
  SERIES_COLORS,
} from "@/components/charts/theme";
import { useChartTheme } from "@/components/charts/use-chart-theme";
import { formatDate } from "@/lib/format";

export interface ScatterDatum {
  x: number;
  y: number;
  /** epoch ms of the day, for the tooltip */
  t: number;
}

interface ScatterCorrelationChartProps {
  data: ScatterDatum[];
  xLabel: string;
  yLabel: string;
  xUnit: string;
  yUnit: string;
  /** OLS line endpoints in data space, or null when not fittable. */
  line: { x1: number; y1: number; x2: number; y2: number } | null;
}

interface TooltipPayloadItem {
  payload: ScatterDatum;
}

function ScatterTooltip({
  active,
  payload,
  xLabel,
  yLabel,
  xUnit,
  yUnit,
  theme,
}: {
  active?: boolean;
  payload?: TooltipPayloadItem[];
  xLabel: string;
  yLabel: string;
  xUnit: string;
  yUnit: string;
  theme: ReturnType<typeof rechartsTheme>;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const d = payload[0]!.payload;
  return (
    <div
      className="rounded-md border px-2.5 py-1.5 text-xs shadow-md"
      style={{
        background: theme.tooltipBg,
        borderColor: theme.tooltipBorder,
        color: theme.tooltipText,
      }}
    >
      <div className="mb-1 font-medium">{formatDate(d.t)}</div>
      <div className="tabular-nums">
        {xLabel}: {d.x.toLocaleString()} {xUnit}
      </div>
      <div className="tabular-nums">
        {yLabel}: {d.y.toLocaleString()} {yUnit}
      </div>
    </div>
  );
}

export function ScatterCorrelationChart({
  data,
  xLabel,
  yLabel,
  xUnit,
  yUnit,
  line,
}: ScatterCorrelationChartProps) {
  const theme = useChartTheme(); // re-reads CSS vars on theme change
  return (
    <div className="h-[340px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ScatterChart margin={{ top: 12, right: 16, bottom: 28, left: 8 }}>
          <CartesianGrid stroke={theme.grid} strokeDasharray="3 3" />
          <XAxis
            type="number"
            dataKey="x"
            name={xLabel}
            domain={["dataMin", "dataMax"]}
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            stroke={theme.axis}
            tickLine={false}
            label={{
              value: `${xLabel}${xUnit ? ` (${xUnit})` : ""}`,
              position: "bottom",
              offset: 12,
              fill: theme.axis,
              fontSize: 11,
            }}
          />
          <YAxis
            type="number"
            dataKey="y"
            name={yLabel}
            domain={["auto", "auto"]}
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            stroke={theme.axis}
            tickLine={false}
            width={52}
            label={{
              value: yUnit || yLabel,
              angle: -90,
              position: "insideLeft",
              fill: theme.axis,
              fontSize: 11,
            }}
          />
          <ZAxis range={[36, 36]} />
          <Tooltip
            cursor={{ stroke: theme.grid }}
            content={
              <ScatterTooltip
                xLabel={xLabel}
                yLabel={yLabel}
                xUnit={xUnit}
                yUnit={yUnit}
                theme={theme}
              />
            }
          />
          {line ? (
            <ReferenceLine
              ifOverflow="extendDomain"
              stroke={SERIES_COLORS[1]}
              strokeWidth={2}
              segment={[
                { x: line.x1, y: line.y1 },
                { x: line.x2, y: line.y2 },
              ]}
            />
          ) : null}
          <Scatter
            data={data}
            fill={SERIES_COLORS[0]}
            fillOpacity={0.75}
            isAnimationActive={false}
          />
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  );
}
