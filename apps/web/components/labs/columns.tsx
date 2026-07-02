"use client";

/**
 * @tanstack/react-table column definitions for the lab analyte table.
 *
 * Columns: analyte / value / unit / reference range / interpretation
 * (StatusBadge) / collected date / verification status / confidence, plus a
 * per-analyte trend sparkline and an expand toggle.
 */

import type { ColumnDef, FilterFn } from "@tanstack/react-table";
import { ChevronDown, ChevronRight, FlaskConical } from "lucide-react";

import { StatusBadge } from "@/components/status";
import { AnalyteSparkline } from "@/components/labs/sparkline";
import {
  confidenceStatus,
  formatRefRange,
  interpretationLabel,
  interpretationStatus,
  isPreliminary,
  panelLabel,
  rowPanel,
  VERIFICATION_META,
} from "@/components/labs/lib";
import { formatDate, formatValueUnit } from "@/lib/format";
import type { LabResult } from "@/lib/types";

/** arrIncludesSome-style filter for the faceted panel + status filters. */
export const includesSome: FilterFn<LabResult> = (row, columnId, filterValue) => {
  const set = filterValue as string[] | undefined;
  if (!set || set.length === 0) return true;
  return set.includes(String(row.getValue(columnId)));
};

export const labColumns: ColumnDef<LabResult>[] = [
  {
    id: "expander",
    header: () => null,
    enableSorting: false,
    cell: ({ row }) => (
      <button
        type="button"
        onClick={() => row.toggleExpanded()}
        aria-label={row.getIsExpanded() ? "Collapse row" : "Expand row"}
        aria-expanded={row.getIsExpanded()}
        className="flex size-6 items-center justify-center rounded text-muted-foreground hover:bg-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        {row.getIsExpanded() ? (
          <ChevronDown className="size-4" />
        ) : (
          <ChevronRight className="size-4" />
        )}
      </button>
    ),
  },
  {
    accessorKey: "display",
    header: "Analyte",
    cell: ({ row }) => {
      const r = row.original;
      return (
        <div className="flex items-center gap-2">
          <FlaskConical
            aria-hidden
            className="size-3.5 shrink-0 text-muted-foreground"
          />
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 font-medium">
              <span className="truncate">{r.display}</span>
              {isPreliminary(r) ? (
                <span
                  aria-hidden
                  className="inline-block size-1.5 rounded-full bg-status-warning"
                  title="Preliminary"
                />
              ) : null}
            </div>
            <div className="text-micro font-mono text-muted-foreground">
              {r.analyte_code}
            </div>
          </div>
        </div>
      );
    },
  },
  {
    id: "panel",
    // Prefer the API's panel; derive locally for old rows without one.
    accessorFn: (row) => rowPanel(row),
    header: "Panel",
    filterFn: includesSome,
    cell: ({ row }) => (
      <span className="text-xs text-muted-foreground">
        {panelLabel(rowPanel(row.original))}
      </span>
    ),
  },
  {
    accessorKey: "value",
    header: "Value",
    cell: ({ row }) => {
      const r = row.original;
      return (
        <span className="font-medium tabular-nums">
          {r.value != null ? formatValueUnit(r.value, "") : (r.value_text ?? "—")}
        </span>
      );
    },
  },
  {
    accessorKey: "unit",
    header: "Unit",
    enableSorting: false,
    cell: ({ row }) => (
      <span className="text-xs text-muted-foreground">{row.original.unit}</span>
    ),
  },
  {
    id: "ref",
    header: "Reference",
    enableSorting: false,
    cell: ({ row }) => (
      <span className="text-xs tabular-nums text-muted-foreground">
        {formatRefRange(row.original)}
      </span>
    ),
  },
  {
    id: "interpretation",
    accessorKey: "interpretation",
    header: "Interpretation",
    filterFn: includesSome,
    cell: ({ row }) => (
      <StatusBadge
        status={interpretationStatus(row.original.interpretation)}
        label={interpretationLabel(row.original.interpretation)}
        variant="soft"
      />
    ),
  },
  {
    id: "trend",
    header: "Trend",
    enableSorting: false,
    cell: ({ row }) => <AnalyteSparkline row={row.original} />,
  },
  {
    accessorKey: "collected_at",
    header: "Collected",
    cell: ({ row }) => (
      <span className="whitespace-nowrap text-xs tabular-nums text-muted-foreground">
        {formatDate(row.original.collected_at)}
      </span>
    ),
  },
  {
    id: "verification_status",
    accessorKey: "verification_status",
    header: "Status",
    filterFn: includesSome,
    cell: ({ row }) => {
      const meta = VERIFICATION_META[row.original.verification_status];
      return <StatusBadge status={meta.level} label={meta.label} variant="soft" />;
    },
  },
  {
    accessorKey: "confidence",
    header: "Conf.",
    cell: ({ row }) => {
      const c = row.original.confidence;
      return (
        <StatusBadge
          status={confidenceStatus(c)}
          label={`${Math.round(c * 100)}%`}
          variant="soft"
        />
      );
    },
  },
];
