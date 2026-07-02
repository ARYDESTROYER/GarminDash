"use client";

/**
 * Labs data table — the most important table in the app.
 *
 * @tanstack/react-table (headless) + shadcn table primitives. Features:
 *  - grouped-by-panel section headers
 *  - faceted panel + status filters (arrIncludesSome), full-text search
 *  - client sorting on any sortable column
 *  - URL-persisted sort / filters / search / expanded via nuqs
 *  - row expansion → reference-band trend chart + inline verify/review panel
 *  - preliminary rows visually flagged
 *  - complete loading / empty / error states (Skeleton)
 */

import {
  flexRender,
  getCoreRowModel,
  getExpandedRowModel,
  getFacetedRowModel,
  getFacetedUniqueValues,
  getFilteredRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnFiltersState,
  type ExpandedState,
  type SortingState,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronsUpDown, Search, X } from "lucide-react";
import {
  parseAsArrayOf,
  parseAsString,
  parseAsStringLiteral,
  useQueryState,
} from "nuqs";
import * as React from "react";

import { LabTrendChart } from "@/components/labs/trend-chart";
import { labColumns } from "@/components/labs/columns";
import {
  panelLabel,
  rowPanel,
  VERIFICATION_META,
} from "@/components/labs/lib";
import { ReviewPanel } from "@/components/labs/review-panel";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useLabs } from "@/lib/queries";
import type { LabResult, VerificationStatus } from "@/lib/types";

const SORT_DIRS = ["asc", "desc"] as const;

function useTableUrlState() {
  const [search, setSearch] = useQueryState(
    "q",
    parseAsString.withDefault(""),
  );
  const [panels, setPanels] = useQueryState(
    "panel",
    parseAsArrayOf(parseAsString).withDefault([]),
  );
  const [statuses, setStatuses] = useQueryState(
    "status",
    parseAsArrayOf(parseAsString).withDefault([]),
  );
  const [sortId, setSortId] = useQueryState(
    "sort",
    parseAsString.withDefault(""),
  );
  const [sortDir, setSortDir] = useQueryState(
    "dir",
    parseAsStringLiteral(SORT_DIRS).withDefault("asc"),
  );
  return {
    search,
    setSearch,
    panels,
    setPanels,
    statuses,
    setStatuses,
    sortId,
    setSortId,
    sortDir,
    setSortDir,
  };
}

function FacetChips({
  label,
  options,
  selected,
  onToggle,
  render,
}: {
  label: string;
  options: string[];
  selected: string[];
  onToggle: (value: string) => void;
  render?: (value: string) => React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="text-xs font-medium text-muted-foreground">{label}:</span>
      {options.map((opt) => {
        const active = selected.includes(opt);
        return (
          <button
            key={opt}
            type="button"
            onClick={() => onToggle(opt)}
            aria-pressed={active}
            className={
              "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring " +
              (active
                ? "border-primary bg-primary/15 text-foreground"
                : "border-border text-muted-foreground hover:bg-muted")
            }
          >
            {render ? render(opt) : opt}
          </button>
        );
      })}
    </div>
  );
}

export function LabsTable() {
  const { data, isLoading, isError, refetch, isFetching } = useLabs();
  const url = useTableUrlState();

  const [expanded, setExpanded] = React.useState<ExpandedState>({});

  const rows = React.useMemo(() => data?.results ?? [], [data]);

  // Derive facet option lists from the data (API panel or local fallback).
  const panelOptions = React.useMemo(
    () => Array.from(new Set(rows.map((r) => rowPanel(r)))).sort(),
    [rows],
  );
  const statusOptions = React.useMemo(
    () => Array.from(new Set(rows.map((r) => r.verification_status))).sort(),
    [rows],
  );

  // Bridge URL state → react-table state.
  const sorting: SortingState = url.sortId
    ? [{ id: url.sortId, desc: url.sortDir === "desc" }]
    : [];

  const columnFilters: ColumnFiltersState = React.useMemo(() => {
    const f: ColumnFiltersState = [];
    if (url.panels.length) f.push({ id: "panel", value: url.panels });
    if (url.statuses.length)
      f.push({ id: "verification_status", value: url.statuses });
    return f;
  }, [url.panels, url.statuses]);

  const table = useReactTable<LabResult>({
    data: rows,
    columns: labColumns,
    state: {
      sorting,
      columnFilters,
      expanded,
      globalFilter: url.search,
    },
    getRowCanExpand: () => true,
    onExpandedChange: setExpanded,
    onSortingChange: (updater) => {
      const next =
        typeof updater === "function" ? updater(sorting) : updater;
      const first = next[0];
      if (!first) {
        void url.setSortId("");
        return;
      }
      void url.setSortId(first.id);
      void url.setSortDir(first.desc ? "desc" : "asc");
    },
    globalFilterFn: (row, _columnId, filterValue) => {
      const q = String(filterValue).toLowerCase().trim();
      if (!q) return true;
      const r = row.original;
      return (
        r.display.toLowerCase().includes(q) ||
        (r.analyte_code ?? "").toLowerCase().includes(q) ||
        panelLabel(rowPanel(r)).toLowerCase().includes(q)
      );
    },
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    getExpandedRowModel: getExpandedRowModel(),
    getFacetedRowModel: getFacetedRowModel(),
    getFacetedUniqueValues: getFacetedUniqueValues(),
  });

  const toggle =
    (list: string[], set: (v: string[]) => void) => (value: string) => {
      set(
        list.includes(value)
          ? list.filter((v) => v !== value)
          : [...list, value],
      );
    };

  const hasFilters =
    url.panels.length > 0 || url.statuses.length > 0 || url.search.length > 0;

  const modelRows = table.getRowModel().rows;
  const leafCount = table.getAllLeafColumns().length;

  // ----- states -----
  if (isError) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 rounded-lg border border-border bg-card p-10 text-center">
        <X aria-hidden className="size-6 text-status-critical" />
        <div>
          <p className="font-medium">Could not load lab results</p>
          <p className="text-sm text-muted-foreground">
            The labs endpoint returned an error.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={() => void refetch()}>
          Retry
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Toolbar: search + faceted filters. */}
      <div className="flex flex-col gap-3 rounded-lg border border-border bg-card p-3 md:flex-row md:flex-wrap md:items-center">
        <div className="relative md:w-64">
          <Search
            aria-hidden
            className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            value={url.search}
            onChange={(e) => void url.setSearch(e.target.value)}
            placeholder="Search analyte or LOINC…"
            aria-label="Search analytes"
            className="h-8 pl-8"
          />
        </div>
        <FacetChips
          label="Panel"
          options={panelOptions}
          selected={url.panels}
          onToggle={toggle(url.panels, (v) => void url.setPanels(v))}
          render={(p) => panelLabel(p)}
        />
        <FacetChips
          label="Status"
          options={statusOptions}
          selected={url.statuses}
          onToggle={toggle(url.statuses, (v) => void url.setStatuses(v))}
          render={(s) => {
            const meta = VERIFICATION_META[s as VerificationStatus];
            return (
              <StatusBadge
                status={meta.level}
                label={meta.label}
                variant="soft"
                className="border-0 px-0 py-0"
              />
            );
          }}
        />
        {hasFilters ? (
          <Button
            size="sm"
            variant="ghost"
            className="h-8 md:ml-auto"
            onClick={() => {
              void url.setSearch("");
              void url.setPanels([]);
              void url.setStatuses([]);
            }}
          >
            <X aria-hidden />
            Clear
          </Button>
        ) : null}
      </div>

      {/* Table. */}
      <div className="rounded-lg border border-border bg-card">
        <Table>
          <TableHeader>
            {table.getHeaderGroups().map((hg) => (
              <TableRow key={hg.id} className="hover:bg-transparent">
                {hg.headers.map((header) => {
                  const canSort = header.column.getCanSort();
                  const sorted = header.column.getIsSorted();
                  return (
                    <TableHead key={header.id}>
                      {header.isPlaceholder ? null : canSort ? (
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className="inline-flex items-center gap-1 rounded font-medium hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        >
                          {flexRender(
                            header.column.columnDef.header,
                            header.getContext(),
                          )}
                          {sorted === "asc" ? (
                            <ArrowUp className="size-3" />
                          ) : sorted === "desc" ? (
                            <ArrowDown className="size-3" />
                          ) : (
                            <ChevronsUpDown className="size-3 opacity-50" />
                          )}
                        </button>
                      ) : (
                        flexRender(
                          header.column.columnDef.header,
                          header.getContext(),
                        )
                      )}
                    </TableHead>
                  );
                })}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {isLoading ? (
              <LoadingRows cols={leafCount} />
            ) : modelRows.length === 0 ? (
              <TableRow className="hover:bg-transparent">
                <TableCell colSpan={leafCount} className="py-12 text-center">
                  <p className="text-sm font-medium">No lab results match</p>
                  <p className="text-xs text-muted-foreground">
                    {hasFilters
                      ? "Try clearing filters or the search box."
                      : "No labs have been ingested yet."}
                  </p>
                </TableCell>
              </TableRow>
            ) : (
              <GroupedRows leafCount={leafCount} rows={modelRows} />
            )}
          </TableBody>
        </Table>
      </div>

      {/* Footer summary. */}
      {!isLoading && modelRows.length > 0 ? (
        <p className="px-1 text-xs text-muted-foreground">
          {modelRows.length} of {rows.length} analytes
          {isFetching ? " · refreshing…" : ""}
        </p>
      ) : null}
    </div>
  );
}

/** Render rows with a panel section header inserted when the panel changes. */
function GroupedRows({
  rows,
  leafCount,
}: {
  rows: ReturnType<
    ReturnType<typeof useReactTable<LabResult>>["getRowModel"]
  >["rows"];
  leafCount: number;
}) {
  let lastPanel: string | null = null;
  const out: React.ReactNode[] = [];

  for (const row of rows) {
    const panel = rowPanel(row.original);
    if (panel !== lastPanel) {
      lastPanel = panel;
      out.push(
        <TableRow key={`group-${panel}`} className="hover:bg-transparent">
          <TableCell
            colSpan={leafCount}
            className="bg-muted/40 py-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground"
          >
            {panelLabel(panel)}
          </TableCell>
        </TableRow>,
      );
    }

    const preliminary = row.original.verification_status === "preliminary";
    out.push(
      <TableRow
        key={row.id}
        data-state={row.getIsExpanded() ? "selected" : undefined}
        className={preliminary ? "bg-status-warning/5" : undefined}
      >
        {row.getVisibleCells().map((cell) => (
          <TableCell key={cell.id}>
            {flexRender(cell.column.columnDef.cell, cell.getContext())}
          </TableCell>
        ))}
      </TableRow>,
    );

    if (row.getIsExpanded()) {
      out.push(
        <TableRow key={`${row.id}-detail`} className="hover:bg-transparent">
          <TableCell colSpan={leafCount} className="bg-background p-4">
            <div className="grid gap-4 lg:grid-cols-2">
              <div className="rounded-md border border-border bg-card p-3">
                <LabTrendChart row={row.original} />
              </div>
              <ReviewPanel row={row.original} />
            </div>
          </TableCell>
        </TableRow>,
      );
    }
  }

  return <>{out}</>;
}

function LoadingRows({ cols }: { cols: number }) {
  return (
    <>
      {Array.from({ length: 8 }).map((_, i) => (
        <TableRow key={i} className="hover:bg-transparent">
          {Array.from({ length: cols }).map((__, j) => (
            <TableCell key={j}>
              <Skeleton className="h-4 w-full" />
            </TableCell>
          ))}
        </TableRow>
      ))}
    </>
  );
}
