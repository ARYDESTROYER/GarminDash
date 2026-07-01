"use client";

import { Check, ChevronDown, SlidersHorizontal } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";

import { TREND_METRICS } from "./metrics";

interface MetricMultiSelectProps {
  selected: string[];
  onToggle: (loinc: string) => void;
  /** Max metrics selectable at once (chart legibility guard). */
  max?: number;
}

/**
 * Accessible multi-select for the metrics plotted on the Trends chart. Each row
 * carries its stable Okabe-Ito swatch AND a check state (non-color channel), and
 * is keyboard-focusable via the underlying Radix menu items.
 */
export function MetricMultiSelect({
  selected,
  onToggle,
  max = 5,
}: MetricMultiSelectProps) {
  const atLimit = selected.length >= max;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="gap-2">
          <SlidersHorizontal aria-hidden />
          Metrics
          <span className="rounded bg-muted px-1.5 text-xs tabular-nums text-muted-foreground">
            {selected.length}
          </span>
          <ChevronDown aria-hidden className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-64">
        <DropdownMenuLabel className="flex items-center justify-between">
          <span>Metrics</span>
          <span className="text-xs font-normal text-muted-foreground">
            {selected.length}/{max}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        <div role="group" aria-label="Select metrics">
          {TREND_METRICS.map((m) => {
            const isSelected = selected.includes(m.loinc);
            const disabled = !isSelected && atLimit;
            return (
              <button
                key={m.loinc}
                type="button"
                role="menuitemcheckbox"
                aria-checked={isSelected}
                disabled={disabled}
                onClick={() => onToggle(m.loinc)}
                className={cn(
                  "flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-sm outline-none transition-colors",
                  "hover:bg-accent focus-visible:bg-accent focus-visible:ring-2 focus-visible:ring-ring",
                  disabled && "pointer-events-none opacity-40",
                )}
              >
                <span
                  aria-hidden
                  className="flex size-4 shrink-0 items-center justify-center rounded-[3px] border"
                  style={{
                    borderColor: m.color,
                    backgroundColor: isSelected ? m.color : "transparent",
                  }}
                >
                  {isSelected ? (
                    <Check className="size-3 text-background" strokeWidth={3} />
                  ) : null}
                </span>
                <span className="flex-1 truncate">{m.display}</span>
                <span className="text-xs tabular-nums text-muted-foreground">
                  {m.unit === "{score}" || m.unit === "{steps}" ? "" : m.unit}
                </span>
              </button>
            );
          })}
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
