import {
  CircleCheck,
  Info,
  OctagonAlert,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";
import * as React from "react";

import { cn } from "@/lib/utils";
import type { StatusLevel } from "@/lib/types";

/**
 * Status channel. Per WCAG 1.4.1 and BUILD_CONTRACT, status is NEVER color
 * alone — every StatusBadge carries a lucide icon AND a text label alongside
 * the Okabe-Ito CVD-safe status color.
 */

interface StatusMeta {
  icon: LucideIcon;
  label: string;
  /** Tailwind classes driven by the --status-* tokens in globals.css. */
  swatch: string;
  text: string;
}

const STATUS_META: Record<StatusLevel, StatusMeta> = {
  normal: {
    icon: CircleCheck,
    label: "Normal",
    swatch: "bg-status-normal text-status-normal-foreground",
    text: "text-status-normal",
  },
  warning: {
    icon: TriangleAlert,
    label: "Warning",
    swatch: "bg-status-warning text-status-warning-foreground",
    text: "text-status-warning",
  },
  critical: {
    icon: OctagonAlert,
    label: "Critical",
    swatch: "bg-status-critical text-status-critical-foreground",
    text: "text-status-critical",
  },
  info: {
    icon: Info,
    label: "Info",
    swatch: "bg-status-info text-status-info-foreground",
    text: "text-status-info",
  },
};

export interface StatusBadgeProps
  extends React.HTMLAttributes<HTMLSpanElement> {
  status: StatusLevel;
  /** Override the default label text (still shows the icon). */
  label?: string;
  /** Solid filled swatch (default) vs subtle outline treatment. */
  variant?: "solid" | "soft";
}

/** Color + icon + text status badge. */
export function StatusBadge({
  status,
  label,
  variant = "solid",
  className,
  ...props
}: StatusBadgeProps) {
  const meta = STATUS_META[status];
  const Icon = meta.icon;
  // NOTE: no role="status" — these badges are static labels, not live
  // regions; the icon + text pair already carries the status accessibly.
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium",
        variant === "solid"
          ? meta.swatch
          : cn("border border-current bg-transparent", meta.text),
        className,
      )}
      {...props}
    >
      <Icon aria-hidden className="size-3 shrink-0" />
      <span>{label ?? meta.label}</span>
    </span>
  );
}

/** Just the icon, for dense table cells. Includes an accessible label. */
export function StatusIcon({
  status,
  className,
}: {
  status: StatusLevel;
  className?: string;
}) {
  const meta = STATUS_META[status];
  const Icon = meta.icon;
  return (
    <span className={cn("inline-flex items-center", meta.text)}>
      <Icon aria-label={meta.label} className={cn("size-4", className)} />
    </span>
  );
}

/** The Okabe-Ito hex for a status level (for charts / inline styles). */
export const STATUS_COLOR: Record<StatusLevel, string> = {
  normal: "#009e73",
  warning: "#e69f00",
  critical: "#d55e00",
  info: "#0072b2",
};

/**
 * Map a numeric value against optional low/high bounds to a StatusLevel.
 * Below low or above high -> warning; well outside (2x the band) -> critical.
 * No bounds -> info.
 */
export function statusForValue(
  value: number | null | undefined,
  low: number | null | undefined,
  high: number | null | undefined,
): StatusLevel {
  if (value == null || Number.isNaN(value)) return "info";
  if (low == null && high == null) return "info";

  const band =
    low != null && high != null ? high - low : Math.abs(value) || 1;

  if (high != null && value > high) {
    return value > high + band ? "critical" : "warning";
  }
  if (low != null && value < low) {
    return value < low - band ? "critical" : "warning";
  }
  return "normal";
}
