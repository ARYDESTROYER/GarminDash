"use client";

/**
 * Robust React wrapper around uPlot for dense Garmin time-series.
 *
 * - SSR-safe: uPlot is only touched inside useEffect (never during render),
 *   and the CSS is imported client-side.
 * - Columnar data: AlignedData is [xSeconds[], y0[], y1[], ...] with x in UNIX
 *   epoch SECONDS ascending (BUILD_CONTRACT §9). Callers convert epoch_ms/2 tuples.
 * - Resize: a ResizeObserver keeps the canvas sized to its container.
 * - Interaction: wheel-zoom + drag-pan added via hooks (only box-zoom is
 *   built in). Double-click resets to full range.
 * - Sync: optional cursor sync group so multiple panels share the x cursor.
 * - Envelope: optional per-bucket min/max band drawn behind the line (LTTB can
 *   drop transient spikes, so the band preserves them visually).
 * - Theme: axis/grid colors are read from CSS custom properties at mount and
 *   re-read (plot recreated) when next-themes' resolvedTheme changes, so the
 *   canvas re-themes with the rest of the UI.
 */

import "uplot/dist/uPlot.min.css";

import { useTheme } from "next-themes";
import type uPlotNS from "uplot";
import * as React from "react";

import { cssVar } from "@/components/charts/theme";
import { cn } from "@/lib/utils";

export interface UplotSeriesConfig {
  label: string;
  /** Line/point stroke color. Defaults to the primary Okabe-Ito blue. */
  stroke?: string;
  /** Fill under the line (optional). */
  fill?: string;
  width?: number;
}

export interface UplotEnvelope {
  /** Lower bound per x (aligned to xSeconds). */
  min: number[];
  /** Upper bound per x (aligned to xSeconds). */
  max: number[];
  fill?: string;
}

export interface UplotChartProps {
  /** UNIX epoch SECONDS, ascending. */
  x: number[];
  /** One array per series, aligned to x. */
  series: number[][];
  seriesConfig: UplotSeriesConfig[];
  /** Optional per-bucket envelope band drawn behind the first series. */
  envelope?: UplotEnvelope;
  height?: number;
  /** uPlot.sync group name to align cursors across panels. */
  syncKey?: string;
  className?: string;
  /** Y-axis label / unit shown on the left axis. */
  unit?: string;
  "aria-label"?: string;
}

const DEFAULT_STROKE = "#4aa3d8";

export function UplotChart({
  x,
  series,
  seriesConfig,
  envelope,
  height = 240,
  syncKey,
  className,
  unit,
  "aria-label": ariaLabel,
}: UplotChartProps) {
  const containerRef = React.useRef<HTMLDivElement | null>(null);
  const plotRef = React.useRef<uPlotNS | null>(null);
  const [ready, setReady] = React.useState(false);
  // Recreate the plot when the theme flips so axis/grid colors are re-read.
  const { resolvedTheme } = useTheme();

  // Build columnar AlignedData: [x, ...series, envMin?, envMax?].
  const data = React.useMemo(() => {
    const cols: number[][] = [x, ...series];
    if (envelope) {
      cols.push(envelope.min, envelope.max);
    }
    return cols as unknown as uPlotNS.AlignedData;
  }, [x, series, envelope]);

  React.useEffect(() => {
    let disposed = false;
    const el = containerRef.current;
    if (!el) return;

    async function mount() {
      const mod = await import("uplot");
      if (disposed || !el) return;
      const uPlot = mod.default;

      const axisColor = cssVar("--chart-axis", "#9aa7b4");
      const gridColor = cssVar("--chart-grid", "#1e2731");

      const uSeries: uPlotNS.Series[] = [{}];
      // Envelope band series (drawn first so it sits behind the line).
      if (envelope) {
        // handled below via a band, but declare placeholder series entries
      }
      seriesConfig.forEach((s) => {
        uSeries.push({
          label: s.label,
          stroke: s.stroke ?? DEFAULT_STROKE,
          fill: s.fill,
          width: s.width ?? 1.5,
          points: { show: false },
        });
      });
      if (envelope) {
        const envFill =
          envelope.fill ?? "color-mix(in oklab, #4aa3d8 22%, transparent)";
        uSeries.push({ label: "min", stroke: "transparent" });
        uSeries.push({
          label: "max",
          stroke: "transparent",
          fill: envFill,
        });
      }

      const bands: uPlotNS.Band[] = [];
      if (envelope) {
        const minIdx = 1 + seriesConfig.length; // index of min series
        const maxIdx = minIdx + 1;
        bands.push({ series: [maxIdx, minIdx] });
      }

      const opts: uPlotNS.Options = {
        width: el.clientWidth || 600,
        height,
        cursor: {
          sync: syncKey
            ? { key: syncKey, scales: ["x", null] }
            : undefined,
          drag: { x: true, y: false, uni: 20 },
        },
        scales: { x: { time: true } },
        legend: { show: true, live: true },
        axes: [
          {
            stroke: axisColor,
            grid: { stroke: gridColor, width: 1 },
            ticks: { stroke: gridColor, width: 1 },
            font: "11px ui-sans-serif, system-ui",
          },
          {
            stroke: axisColor,
            grid: { stroke: gridColor, width: 1 },
            ticks: { stroke: gridColor, width: 1 },
            font: "11px ui-sans-serif, system-ui",
            label: unit,
          },
        ],
        series: uSeries,
        bands,
        hooks: {
          // Wheel-zoom + drag-pan on the x scale.
          ready: [
            (u) => {
              const over = u.over;
              let panning = false;
              let startX = 0;
              let startMin = 0;
              let startMax = 0;

              over.addEventListener(
                "wheel",
                (e: WheelEvent) => {
                  e.preventDefault();
                  const rect = over.getBoundingClientRect();
                  const cursorX = e.clientX - rect.left;
                  const xVal = u.posToVal(cursorX, "x");
                  const xScale = u.scales.x;
                  const min = xScale?.min ?? u.data[0]![0]!;
                  const max =
                    xScale?.max ?? u.data[0]![u.data[0]!.length - 1]!;
                  const factor = e.deltaY < 0 ? 0.85 : 1.176;
                  const newMin = xVal - (xVal - min) * factor;
                  const newMax = xVal + (max - xVal) * factor;
                  u.setScale("x", { min: newMin, max: newMax });
                },
                { passive: false },
              );

              over.addEventListener("mousedown", (e: MouseEvent) => {
                if (e.button !== 0 || !e.shiftKey) return;
                panning = true;
                startX = e.clientX;
                const xScale = u.scales.x;
                startMin = xScale?.min ?? u.data[0]![0]!;
                startMax =
                  xScale?.max ?? u.data[0]![u.data[0]!.length - 1]!;
              });
              window.addEventListener("mousemove", (e: MouseEvent) => {
                if (!panning) return;
                const dxPx = e.clientX - startX;
                const range = startMax - startMin;
                const dxVal = (dxPx / over.clientWidth) * range;
                u.setScale("x", {
                  min: startMin - dxVal,
                  max: startMax - dxVal,
                });
              });
              window.addEventListener("mouseup", () => {
                panning = false;
              });
              over.addEventListener("dblclick", () => {
                const xs = u.data[0]!;
                u.setScale("x", {
                  min: xs[0]!,
                  max: xs[xs.length - 1]!,
                });
              });
            },
          ],
        },
      };

      const plot = new uPlot(opts, data, el);
      plotRef.current = plot;
      setReady(true);

      const ro = new ResizeObserver(() => {
        if (plotRef.current) {
          plotRef.current.setSize({
            width: el.clientWidth || 600,
            height,
          });
        }
      });
      ro.observe(el);

      // Store observer on the element for cleanup.
      (el as unknown as { __ro?: ResizeObserver }).__ro = ro;
    }

    void mount();

    return () => {
      disposed = true;
      const ro = (el as unknown as { __ro?: ResizeObserver }).__ro;
      ro?.disconnect();
      plotRef.current?.destroy();
      plotRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [height, syncKey, unit, resolvedTheme]);

  // Push new data on prop change without recreating the plot.
  React.useEffect(() => {
    if (ready && plotRef.current) {
      plotRef.current.setData(data);
    }
  }, [data, ready]);

  return (
    <div
      ref={containerRef}
      role="img"
      aria-label={ariaLabel ?? seriesConfig.map((s) => s.label).join(", ")}
      className={cn("w-full", className)}
      style={{ height }}
    />
  );
}

/** Convert [epoch_ms, value][] tuples to uPlot columnar (x seconds, y). */
export function toColumnar(
  points: Array<[number, number]>,
): { x: number[]; y: number[] } {
  const x: number[] = [];
  const y: number[] = [];
  for (const [ms, v] of points) {
    x.push(Math.round(ms / 1000));
    y.push(v);
  }
  return { x, y };
}
