"use client";

/**
 * Dense daily activity streams rendered with uPlot (the dense-time-series engine
 * per ARCHITECTURE §9). Steps volume plus overlaid physiological streams (resting
 * heart rate, stress) share a synced x cursor so spikes line up across panels.
 */

import * as React from "react";

import { UplotChart, toColumnar } from "@/components/charts/UplotChart";
import { SERIES_COLORS } from "@/components/charts/theme";
import { useTimeseries } from "@/lib/queries";
import { LOINC } from "@/components/activity/useActivityData";

const SYNC_KEY = "activity-streams";

interface StreamPanelProps {
  loinc: string;
  label: string;
  unit: string;
  color: string;
}

function StreamPanel({ loinc, label, unit, color }: StreamPanelProps) {
  const q = useTimeseries({ loinc, agg: "raw" });

  const cols = React.useMemo(() => {
    if (!q.data) return null;
    return toColumnar(q.data.points);
  }, [q.data]);

  return (
    <div>
      <div className="mb-1 flex items-center justify-between">
        <span className="text-xs font-medium text-muted-foreground">
          {label}
        </span>
        <span className="text-[10px] uppercase tracking-wide text-muted-foreground/70">
          {unit}
        </span>
      </div>
      {cols && cols.x.length > 0 ? (
        <UplotChart
          x={cols.x}
          series={[cols.y]}
          seriesConfig={[{ label, stroke: color, width: 1.5 }]}
          height={140}
          syncKey={SYNC_KEY}
          unit={unit}
          aria-label={`${label} daily stream over the last 90 days`}
        />
      ) : (
        <div className="flex h-[140px] items-center justify-center text-xs text-muted-foreground">
          No data
        </div>
      )}
    </div>
  );
}

export function DailyStreams() {
  return (
    <div className="space-y-4">
      <StreamPanel
        loinc={LOINC.steps}
        label="Steps"
        unit="steps"
        color={SERIES_COLORS[0]}
      />
      <StreamPanel
        loinc={LOINC.heartRate}
        label="Heart rate"
        unit="/min"
        color={SERIES_COLORS[1]}
      />
      <StreamPanel
        loinc={LOINC.stress}
        label="Stress"
        unit="score"
        color={SERIES_COLORS[3]}
      />
      <p className="text-[11px] text-muted-foreground">
        Scroll to zoom, shift-drag to pan, double-click to reset. Cursors are
        synced across panels.
      </p>
    </div>
  );
}
