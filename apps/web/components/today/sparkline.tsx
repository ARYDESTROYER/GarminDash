"use client";

import { Area, AreaChart, ResponsiveContainer, YAxis } from "recharts";

/**
 * Tiny KPI sparkline (Recharts — the declarative/sparse engine per §9.3).
 * Takes columnar [epoch_ms, value] points and renders a filled area trend.
 */
export function Sparkline({
  points,
  color,
}: {
  points: Array<[number, number]>;
  color: string;
}) {
  const data = points.map(([t, v]) => ({ t, v }));
  const gradientId = `spark-${color.replace("#", "")}`;
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 2, right: 0, bottom: 0, left: 0 }}>
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity={0.35} />
            <stop offset="100%" stopColor={color} stopOpacity={0} />
          </linearGradient>
        </defs>
        <YAxis hide domain={["dataMin", "dataMax"]} />
        <Area
          type="monotone"
          dataKey="v"
          stroke={color}
          strokeWidth={1.5}
          fill={`url(#${gradientId})`}
          isAnimationActive={false}
          dot={false}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}
