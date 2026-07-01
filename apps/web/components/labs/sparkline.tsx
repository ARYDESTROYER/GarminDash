"use client";

/**
 * Minimal per-analyte trend sparkline (Recharts — sparse/declarative view per
 * ARCHITECTURE §9.3). No axes/tooltip; a single out-of-range dot is marked.
 */

import { Line, LineChart, ReferenceLine, ResponsiveContainer } from "recharts";

import { STATUS_COLORS } from "@/components/charts/theme";
import type { LabResult } from "@/lib/types";
import { analyteTrend } from "@/components/labs/lib";

export function AnalyteSparkline({ row }: { row: LabResult }) {
  const trend = analyteTrend(row);
  if (trend.length < 2) {
    return <span className="text-xs text-muted-foreground">—</span>;
  }

  const data = trend.map((p, i) => ({ i, value: p.value }));
  const anyOut = trend.some((p) => p.outOfRange);
  const stroke = anyOut ? STATUS_COLORS.warning : STATUS_COLORS.info;
  const last = trend[trend.length - 1]!;

  return (
    <div
      className="h-8 w-24"
      aria-label={`Trend of ${trend.length} readings, latest ${last.value}`}
      role="img"
    >
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 4, right: 2, bottom: 4, left: 2 }}>
          {last.refHigh != null ? (
            <ReferenceLine
              y={last.refHigh}
              stroke="var(--chart-grid)"
              strokeDasharray="2 2"
            />
          ) : null}
          {last.refLow != null ? (
            <ReferenceLine
              y={last.refLow}
              stroke="var(--chart-grid)"
              strokeDasharray="2 2"
            />
          ) : null}
          <Line
            type="monotone"
            dataKey="value"
            stroke={stroke}
            strokeWidth={1.5}
            dot={false}
            isAnimationActive={false}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
