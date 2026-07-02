"use client";

import * as React from "react";

import { UplotChart } from "@/components/charts/UplotChart";

import { lttb } from "./lttb";
import { TrendsChart } from "./trends-chart";
import type { PreparedMetric } from "./use-trends-data";

interface TrendsOverviewProps {
  /** First selected metric drives the overview silhouette. */
  metric: PreparedMetric;
  /** Full data extent [startSec, endSec]. */
  extent: [number, number];
  /** Current visible window [startSec, endSec]. */
  window: [number, number];
  onWindowChange: (win: [number, number]) => void;
  height?: number;
}

/**
 * Bottom brush/overview chart. Shows the full-range silhouette of the first
 * metric (synced x cursor with the main chart) and a draggable selection window
 * that drives the main chart's visible range. Handles + body are keyboard-
 * focusable and adjustable with arrow keys.
 */
export function TrendsOverview({
  metric,
  extent,
  window: win,
  onWindowChange,
  height = 72,
}: TrendsOverviewProps) {
  const trackRef = React.useRef<HTMLDivElement | null>(null);
  const [extStart, extEnd] = extent;
  const extSpan = extEnd - extStart || 1;

  const overview = React.useMemo(() => {
    // Coarse silhouette: LTTB to ~400 points is plenty for the overview.
    const ds = lttb(metric.x, metric.y, 400);
    return ds;
  }, [metric.x, metric.y]);

  const pct = (sec: number) => ((sec - extStart) / extSpan) * 100;
  const clamp = (v: number, lo: number, hi: number) =>
    Math.min(hi, Math.max(lo, v));

  const secFromClientX = React.useCallback(
    (clientX: number): number => {
      const el = trackRef.current;
      if (!el) return win[0];
      const rect = el.getBoundingClientRect();
      const ratio = clamp((clientX - rect.left) / rect.width, 0, 1);
      return extStart + ratio * extSpan;
    },
    [extStart, extSpan, win],
  );

  type DragMode = "move" | "start" | "end";
  const dragRef = React.useRef<{
    mode: DragMode;
    grabSec: number;
    winStart: number;
    winEnd: number;
  } | null>(null);

  const onPointerDown = (mode: DragMode) => (e: React.PointerEvent) => {
    e.preventDefault();
    (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
    dragRef.current = {
      mode,
      grabSec: secFromClientX(e.clientX),
      winStart: win[0],
      winEnd: win[1],
    };
  };

  const onPointerMove = (e: React.PointerEvent) => {
    const d = dragRef.current;
    if (!d) return;
    const cur = secFromClientX(e.clientX);
    const minSpan = extSpan * 0.02;
    if (d.mode === "move") {
      const delta = cur - d.grabSec;
      let ns = d.winStart + delta;
      let ne = d.winEnd + delta;
      const w = d.winEnd - d.winStart;
      if (ns < extStart) {
        ns = extStart;
        ne = extStart + w;
      }
      if (ne > extEnd) {
        ne = extEnd;
        ns = extEnd - w;
      }
      onWindowChange([ns, ne]);
    } else if (d.mode === "start") {
      const ns = clamp(cur, extStart, d.winEnd - minSpan);
      onWindowChange([ns, d.winEnd]);
    } else {
      const ne = clamp(cur, d.winStart + minSpan, extEnd);
      onWindowChange([d.winStart, ne]);
    }
  };

  const onPointerUp = (e: React.PointerEvent) => {
    (e.target as HTMLElement).releasePointerCapture?.(e.pointerId);
    dragRef.current = null;
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    const step = extSpan * 0.05;
    const w = win[1] - win[0];
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      const ns = clamp(win[0] - step, extStart, extEnd - w);
      onWindowChange([ns, ns + w]);
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      const ns = clamp(win[0] + step, extStart, extEnd - w);
      onWindowChange([ns, ns + w]);
    }
  };

  /** Arrow keys resize the window by nudging one edge (keyboard-operable). */
  const onHandleKeyDown =
    (edge: "start" | "end") => (e: React.KeyboardEvent) => {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      e.stopPropagation(); // don't also pan the window body
      const step = extSpan * 0.02;
      const minSpan = extSpan * 0.02;
      const delta = e.key === "ArrowLeft" ? -step : step;
      if (edge === "start") {
        onWindowChange([
          clamp(win[0] + delta, extStart, win[1] - minSpan),
          win[1],
        ]);
      } else {
        onWindowChange([
          win[0],
          clamp(win[1] + delta, win[0] + minSpan, extEnd),
        ]);
      }
    };

  const leftPct = clamp(pct(win[0]), 0, 100);
  const rightPct = clamp(pct(win[1]), 0, 100);
  const widthPct = Math.max(0.5, rightPct - leftPct);

  return (
    <div className="relative select-none">
      <UplotChart
        key={metric.loinc}
        x={overview.x}
        series={[overview.y]}
        seriesConfig={[
          { label: metric.display, stroke: metric.color, width: 1 },
        ]}
        syncKey={TrendsChart.SYNC_KEY}
        height={height}
        aria-label={`Overview of ${metric.display} over the full range`}
      />
      {/* Brush overlay sits on top of the uPlot canvas' plotting area. */}
      <div
        ref={trackRef}
        className="pointer-events-none absolute inset-0"
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
      >
        {/* Dimmed out-of-window regions. */}
        <div
          aria-hidden
          className="absolute inset-y-0 left-0 bg-background/60"
          style={{ width: `${leftPct}%` }}
        />
        <div
          aria-hidden
          className="absolute inset-y-0 right-0 bg-background/60"
          style={{ width: `${100 - rightPct}%` }}
        />
        {/* Selection window (draggable body). */}
        <div
          role="slider"
          tabIndex={0}
          aria-label="Visible time window"
          aria-valuemin={extStart}
          aria-valuemax={extEnd}
          aria-valuenow={Math.round(win[0])}
          onPointerDown={onPointerDown("move")}
          onKeyDown={onKeyDown}
          className="pointer-events-auto absolute inset-y-0 cursor-grab rounded-sm border border-primary/70 bg-primary/10 outline-none focus-visible:ring-2 focus-visible:ring-ring active:cursor-grabbing"
          style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
        >
          {/* Resize handles — pointer-draggable AND arrow-key operable. */}
          <div
            role="slider"
            aria-label="Adjust window start"
            aria-orientation="horizontal"
            aria-valuemin={extStart}
            aria-valuemax={extEnd}
            aria-valuenow={Math.round(win[0])}
            tabIndex={0}
            onPointerDown={onPointerDown("start")}
            onKeyDown={onHandleKeyDown("start")}
            className="pointer-events-auto absolute inset-y-0 -left-1 w-2 cursor-ew-resize rounded-sm bg-primary/80 outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
          <div
            role="slider"
            aria-label="Adjust window end"
            aria-orientation="horizontal"
            aria-valuemin={extStart}
            aria-valuemax={extEnd}
            aria-valuenow={Math.round(win[1])}
            tabIndex={0}
            onPointerDown={onPointerDown("end")}
            onKeyDown={onHandleKeyDown("end")}
            className="pointer-events-auto absolute inset-y-0 -right-1 w-2 cursor-ew-resize rounded-sm bg-primary/80 outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
        </div>
      </div>
    </div>
  );
}
