"use client";

import { cn } from "@/lib/utils";

import { RANGE_PRESETS } from "./metrics";

interface RangePresetsProps {
  value: string;
  onChange: (key: string) => void;
}

/**
 * Segmented range-preset control (7D / 30D / 90D / 1Y). Rendered as a radio
 * group so it is keyboard-navigable and announces the active window.
 */
export function RangePresets({ value, onChange }: RangePresetsProps) {
  return (
    <div
      role="radiogroup"
      aria-label="Time range"
      className="inline-flex items-center gap-0.5 rounded-md border border-border bg-muted/40 p-0.5"
    >
      {RANGE_PRESETS.map((preset) => {
        const active = preset.key === value;
        return (
          <button
            key={preset.key}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(preset.key)}
            className={cn(
              "rounded px-2.5 py-1 text-xs font-medium tabular-nums outline-none transition-colors",
              "focus-visible:ring-2 focus-visible:ring-ring",
              active
                ? "bg-primary text-primary-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {preset.label}
          </button>
        );
      })}
    </div>
  );
}
