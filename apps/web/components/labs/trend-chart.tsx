"use client";

/**
 * Reference-band trend chart shown when a row is expanded. Recharts per
 * ARCHITECTURE §9.3: <ReferenceArea> normal-range shading placed BEFORE
 * <Line> (z-order), ifOverflow="extendDomain" so the band is never dropped,
 * out-of-range points marked via a custom dot. Preliminary current reading is
 * excluded from the line (analyteTrend handles that).
 */

import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { AXIS_TICK_STYLE, STATUS_COLORS } from "@/components/charts/theme";
import { formatDate } from "@/lib/format";
import type { LabResult } from "@/lib/types";
import { analyteTrend, formatRefRange, type TrendPoint } from "@/components/labs/lib";

interface DotProps {
  cx?: number;
  cy?: number;
  payload?: TrendPoint;
}

function OutOfRangeDot({ cx, cy, payload }: DotProps) {
  if (cx == null || cy == null || !payload) return null;
  const out = payload.outOfRange;
  return (
    <circle
      cx={cx}
      cy={cy}
      r={out ? 4 : 2.5}
      fill={out ? STATUS_COLORS.warning : STATUS_COLORS.info}
      stroke="var(--card)"
      strokeWidth={1}
    />
  );
}

interface TrendTooltipProps {
  active?: boolean;
  payload?: Array<{ payload: TrendPoint }>;
  unit: string;
}

function TrendTooltip({ active, payload, unit }: TrendTooltipProps) {
  if (!active || !payload?.length) return null;
  const p = payload[0]!.payload;
  return (
    <div className="rounded-md border border-border bg-popover px-2.5 py-1.5 text-xs text-popover-foreground shadow-md">
      <div className="font-medium tabular-nums">
        {p.value} {unit}
      </div>
      <div className="text-muted-foreground">{formatDate(p.t)}</div>
      {p.outOfRange ? (
        <div className="mt-0.5 text-status-warning">Out of range</div>
      ) : null}
    </div>
  );
}

export function LabTrendChart({ row }: { row: LabResult }) {
  const trend = analyteTrend(row);

  if (trend.length < 2) {
    return (
      <div className="flex h-[220px] items-center justify-center text-sm text-muted-foreground">
        Not enough verified readings to plot a trend.
      </div>
    );
  }

  const refLow = row.ref_low;
  const refHigh = row.ref_high;

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>
          {trend.length} verified readings · reference {formatRefRange(row)}{" "}
          {row.unit}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span
            className="inline-block size-2 rounded-full"
            style={{ background: STATUS_COLORS.warning }}
            aria-hidden
          />
          out of range
        </span>
      </div>
      <div className="h-[240px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={trend}
            margin={{ top: 8, right: 12, bottom: 4, left: 4 }}
          >
            {/* Reference band FIRST (renders under the line). */}
            {refLow != null || refHigh != null ? (
              <ReferenceArea
                y1={refLow ?? undefined}
                y2={refHigh ?? undefined}
                ifOverflow="extendDomain"
                fill={STATUS_COLORS.normal}
                fillOpacity={0.1}
                stroke={STATUS_COLORS.normal}
                strokeOpacity={0.25}
                strokeDasharray="3 3"
              />
            ) : null}
            <CartesianGrid stroke="var(--chart-grid)" strokeDasharray="3 3" />
            <XAxis
              dataKey="t"
              type="number"
              domain={["dataMin", "dataMax"]}
              scale="time"
              tickFormatter={(v) => formatDate(v)}
              tick={AXIS_TICK_STYLE}
              stroke="var(--chart-axis)"
              minTickGap={40}
            />
            <YAxis
              tick={AXIS_TICK_STYLE}
              stroke="var(--chart-axis)"
              width={44}
              domain={["auto", "auto"]}
            />
            <Tooltip
              content={<TrendTooltip unit={row.unit} />}
              cursor={{ stroke: "var(--chart-axis)", strokeWidth: 1 }}
            />
            <Line
              type="monotone"
              dataKey="value"
              stroke={STATUS_COLORS.info}
              strokeWidth={2}
              dot={<OutOfRangeDot />}
              activeDot={{ r: 5 }}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
