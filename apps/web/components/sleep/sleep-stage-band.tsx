"use client";

/**
 * Custom sleep-stage band visualization.
 *
 * Each night is a full-width horizontal bar split into proportional
 * Deep → Light → REM → Awake segments (ordered like a hypnogram, deep at the
 * bottom of the sleep "depth" but read left→right here for density). Uses the
 * exact Okabe-Ito sleep-stage tokens (--sleep-*). The stage is carried by BOTH
 * color AND a text label in the tooltip/legend, never color alone.
 */

import * as React from "react";

import { SLEEP_COLORS } from "@/components/charts/theme";
import { formatDate, formatDuration } from "@/lib/format";

import type { SleepNight } from "./use-sleep";

const STAGES = [
  { key: "deep", label: "Deep", color: SLEEP_COLORS.deep },
  { key: "light", label: "Light", color: SLEEP_COLORS.light },
  { key: "rem", label: "REM", color: SLEEP_COLORS.rem },
  { key: "awake", label: "Awake", color: SLEEP_COLORS.awake },
] as const;

type StageKey = (typeof STAGES)[number]["key"];

export function SleepStageLegend() {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-1">
      {STAGES.map((s) => (
        <li key={s.key} className="flex items-center gap-1.5 text-xs">
          <span
            aria-hidden
            className="inline-block size-2.5 rounded-[3px]"
            style={{ backgroundColor: s.color }}
          />
          <span className="text-muted-foreground">{s.label}</span>
        </li>
      ))}
    </ul>
  );
}

function StageBar({ night }: { night: SleepNight }) {
  const inBed = night.inBed || 1;
  return (
    <div
      className="flex h-6 w-full overflow-hidden rounded-sm"
      role="img"
      aria-label={`${formatDate(night.date)}: deep ${formatDuration(
        night.deep,
      )}, light ${formatDuration(night.light)}, REM ${formatDuration(
        night.rem,
      )}, awake ${formatDuration(night.awake)}`}
    >
      {STAGES.map((s) => {
        const secs = night[s.key as StageKey];
        const pct = (secs / inBed) * 100;
        if (pct <= 0) return null;
        return (
          <div
            key={s.key}
            className="group/seg relative h-full min-w-[2px] transition-[filter] hover:brightness-110"
            style={{ width: `${pct}%`, backgroundColor: s.color }}
            title={`${s.label} — ${formatDuration(secs)}`}
          />
        );
      })}
    </div>
  );
}

export function SleepStageBand({ nights }: { nights: SleepNight[] }) {
  // Show most-recent night first.
  const ordered = React.useMemo(() => [...nights].reverse(), [nights]);
  return (
    <div className="space-y-2">
      {ordered.map((night) => (
        <div key={night.date} className="flex items-center gap-3">
          <span className="w-14 shrink-0 text-xs tabular-nums text-muted-foreground">
            {formatDate(night.date).replace(/,.*/, "")}
          </span>
          <div className="flex-1">
            <StageBar night={night} />
          </div>
          <span className="w-14 shrink-0 text-right text-xs tabular-nums text-muted-foreground">
            {formatDuration(night.total)}
          </span>
        </div>
      ))}
    </div>
  );
}
