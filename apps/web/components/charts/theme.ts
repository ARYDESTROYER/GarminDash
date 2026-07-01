/**
 * Shared Recharts theme + color helpers. Recharts is CLIENT-ONLY; import this
 * from "use client" components. Colors are read from the Okabe-Ito palette so
 * charts stay CVD-safe and consistent with the status channel.
 */

import type { StatusLevel } from "@/lib/types";

/** Okabe-Ito categorical series palette (order chosen for max separability). */
export const SERIES_COLORS = [
  "#0072b2", // blue
  "#e69f00", // orange
  "#009e73", // green
  "#cc79a7", // reddish purple
  "#56b4e9", // sky blue
  "#d55e00", // vermillion
  "#f0e442", // yellow (avoid thin lines/text)
] as const;

/** Sleep-stage colors, aligned with globals.css --sleep-* tokens. */
export const SLEEP_COLORS = {
  awake: "#e69f00",
  rem: "#cc79a7",
  light: "#56b4e9",
  deep: "#0072b2",
} as const;

export const STATUS_COLORS: Record<StatusLevel, string> = {
  normal: "#009e73",
  warning: "#e69f00",
  critical: "#d55e00",
  info: "#0072b2",
};

/** Pick a series color by index (wraps). */
export function seriesColor(index: number): string {
  return SERIES_COLORS[index % SERIES_COLORS.length]!;
}

/**
 * Resolve a CSS custom property to its computed value at runtime (browser
 * only). Falls back to the provided default during SSR. Useful for feeding
 * theme-driven axis/grid colors into canvas-based charts (uPlot).
 */
export function cssVar(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const value = getComputedStyle(document.documentElement)
    .getPropertyValue(name)
    .trim();
  return value || fallback;
}

export interface RechartsTheme {
  grid: string;
  axis: string;
  tooltipBg: string;
  tooltipBorder: string;
  tooltipText: string;
}

/** Theme values for Recharts axes/grid/tooltips, resolved from CSS tokens. */
export function rechartsTheme(): RechartsTheme {
  return {
    grid: cssVar("--chart-grid", "#1e2731"),
    axis: cssVar("--chart-axis", "#9aa7b4"),
    tooltipBg: cssVar("--popover", "#11161c"),
    tooltipBorder: cssVar("--border", "#232c36"),
    tooltipText: cssVar("--popover-foreground", "#e6edf3"),
  };
}

/** Common Recharts <CartesianGrid>/<XAxis> prop bundles. */
export const AXIS_TICK_STYLE = {
  fontSize: 11,
  fontVariantNumeric: "tabular-nums",
} as const;
