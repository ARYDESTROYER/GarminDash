"use client";

/**
 * Lagged cross-correlation mini-bar (±maxLag days). Recharts BarChart.
 * Bars are colored by sign (Okabe-Ito blue = positive, orange = negative) and
 * low-n lags are drawn at reduced opacity so they read as "not trustworthy"
 * without relying on color alone. The peak |r| lag is highlighted.
 */

import {
  Bar,
  BarChart,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { AXIS_TICK_STYLE, rechartsTheme } from "@/components/charts/theme";
import { useChartTheme } from "@/components/charts/use-chart-theme";
import type { LagPoint } from "@/components/correlations/stats";

const POS = "#0072b2"; // blue
const NEG = "#e69f00"; // orange

interface LagChartProps {
  data: LagPoint[];
  /** lags with n below this are treated as unreliable (dimmed). */
  minN: number;
  /** the lag with the largest |r| among reliable lags, for highlight. */
  peakLag: number | null;
}

interface TooltipPayloadItem {
  payload: LagPoint;
}

function LagTooltip({
  active,
  payload,
  minN,
  theme,
}: {
  active?: boolean;
  payload?: TooltipPayloadItem[];
  minN: number;
  theme: ReturnType<typeof rechartsTheme>;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const d = payload[0]!.payload;
  const lead =
    d.lag === 0
      ? "same day"
      : d.lag > 0
        ? `Y leads by ${d.lag}d`
        : `X leads by ${-d.lag}d`;
  return (
    <div
      className="rounded-md border px-2.5 py-1.5 text-xs shadow-md"
      style={{
        background: theme.tooltipBg,
        borderColor: theme.tooltipBorder,
        color: theme.tooltipText,
      }}
    >
      <div className="mb-0.5 font-medium">
        lag {d.lag > 0 ? `+${d.lag}` : d.lag}d · {lead}
      </div>
      <div className="tabular-nums">
        r = {Number.isFinite(d.r) ? d.r.toFixed(3) : "—"}
      </div>
      <div className="tabular-nums text-muted-foreground">
        n = {d.n}
        {d.n < minN ? " · low n" : ""}
      </div>
    </div>
  );
}

export function LagChart({ data, minN, peakLag }: LagChartProps) {
  const theme = useChartTheme(); // re-reads CSS vars on theme change
  return (
    <div className="h-[160px] w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart
          data={data}
          margin={{ top: 6, right: 8, bottom: 18, left: 0 }}
          barCategoryGap={1}
        >
          <XAxis
            dataKey="lag"
            type="number"
            domain={["dataMin", "dataMax"]}
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            stroke={theme.axis}
            tickLine={false}
            ticks={tickValues(data)}
            label={{
              value: "lag (days)  ·  + = X leads later Y",
              position: "bottom",
              offset: 6,
              fill: theme.axis,
              fontSize: 10,
            }}
          />
          <YAxis
            domain={[-1, 1]}
            ticks={[-1, -0.5, 0, 0.5, 1]}
            tick={{ ...AXIS_TICK_STYLE, fill: theme.axis }}
            stroke={theme.axis}
            tickLine={false}
            width={30}
          />
          <ReferenceLine y={0} stroke={theme.axis} strokeWidth={1} />
          <Tooltip
            cursor={{ fill: theme.grid, fillOpacity: 0.3 }}
            content={<LagTooltip minN={minN} theme={theme} />}
          />
          <Bar dataKey="r" isAnimationActive={false} radius={[1, 1, 0, 0]}>
            {data.map((d) => {
              const reliable = d.n >= minN && Number.isFinite(d.r);
              const isPeak = peakLag != null && d.lag === peakLag;
              return (
                <Cell
                  key={d.lag}
                  fill={d.r >= 0 ? POS : NEG}
                  fillOpacity={reliable ? (isPeak ? 1 : 0.85) : 0.28}
                  stroke={isPeak ? theme.tooltipText : "none"}
                  strokeWidth={isPeak ? 1 : 0}
                />
              );
            })}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

/** Sparse, readable tick set for the lag axis. */
function tickValues(data: LagPoint[]): number[] {
  if (data.length === 0) return [];
  const min = data[0]!.lag;
  const max = data[data.length - 1]!.lag;
  const out: number[] = [];
  const step = Math.max(1, Math.round((max - min) / 6 / 5) * 5);
  for (let v = min; v <= max; v += step) out.push(v);
  if (!out.includes(0)) out.push(0);
  if (!out.includes(max)) out.push(max);
  return out.sort((a, b) => a - b);
}
