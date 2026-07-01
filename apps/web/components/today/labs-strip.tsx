"use client";

import Link from "next/link";
import { ChevronRight, FlaskConical } from "lucide-react";

import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge, StatusIcon } from "@/components/status";
import { useLabs } from "@/lib/queries";
import { formatDate, formatValueUnit } from "@/lib/format";
import type { Interpretation, LabResult, StatusLevel } from "@/lib/types";

/** Map a lab interpretation flag to the shared status channel. */
function statusForInterpretation(interp: Interpretation): StatusLevel {
  switch (interp) {
    case "N":
      return "normal";
    case "H":
    case "L":
    case "A":
      return "warning";
    case "HH":
    case "LL":
      return "critical";
    default:
      return "info";
  }
}

function interpLabel(interp: Interpretation): string {
  switch (interp) {
    case "N":
      return "In range";
    case "H":
      return "High";
    case "L":
      return "Low";
    case "HH":
      return "Critical high";
    case "LL":
      return "Critical low";
    case "A":
      return "Abnormal";
    default:
      return "Unknown";
  }
}

function refText(r: LabResult): string {
  if (r.ref_text) return r.ref_text;
  if (r.ref_low != null && r.ref_high != null) return `${r.ref_low}–${r.ref_high}`;
  if (r.ref_high != null) return `<${r.ref_high}`;
  if (r.ref_low != null) return `>${r.ref_low}`;
  return "—";
}

/** Latest labs summary strip: most recent draw, flagged rows first. */
export function LabsStrip() {
  const { data, isPending, isError, refetch } = useLabs();

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="flex items-center gap-2">
          <FlaskConical className="size-4 text-status-info" />
          Latest labs
        </CardTitle>
        <Link
          href="/labs"
          className="inline-flex items-center gap-0.5 rounded-sm text-xs text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          All results
          <ChevronRight aria-hidden className="size-3.5" />
        </Link>
      </CardHeader>
      <CardContent>
        {isPending ? (
          <div className="space-y-2">
            {Array.from({ length: 4 }).map((_, i) => (
              <Skeleton key={i} className="h-8 w-full" />
            ))}
          </div>
        ) : isError ? (
          <div className="flex flex-col items-start gap-2 py-2">
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <StatusIcon status="critical" />
              Couldn&apos;t load labs.
            </div>
            <button
              type="button"
              onClick={() => void refetch()}
              className="rounded-md border border-border px-2 py-1 text-xs hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              Retry
            </button>
          </div>
        ) : data && data.results.length > 0 ? (
          <LabsList results={data.results} />
        ) : (
          <p className="py-4 text-sm text-muted-foreground">
            No lab results yet. Import a report to see analytes here.
          </p>
        )}
      </CardContent>
    </Card>
  );
}

function LabsList({ results }: { results: LabResult[] }) {
  // Latest collection date; flagged (out-of-range or unverified) first.
  const latestDate = results.reduce(
    (max, r) => (r.collected_at > max ? r.collected_at : max),
    results[0]?.collected_at ?? "",
  );
  const abnormal = results.filter((r) => r.interpretation !== "N").length;

  const sorted = [...results].sort((a, b) => {
    const aFlag = a.interpretation !== "N" ? 0 : 1;
    const bFlag = b.interpretation !== "N" ? 0 : 1;
    if (aFlag !== bFlag) return aFlag - bFlag;
    return a.display.localeCompare(b.display);
  });
  const shown = sorted.slice(0, 6);

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>Drawn {formatDate(latestDate)}</span>
        <span>
          {results.length} analytes · {abnormal} flagged
        </span>
      </div>
      <ul className="divide-y divide-border">
        {shown.map((r) => {
          const status = statusForInterpretation(r.interpretation);
          const unverified =
            r.verification_status === "preliminary" ||
            r.verification_status === "registered";
          return (
            <li
              key={r.id}
              className="flex items-center justify-between gap-2 py-1.5"
            >
              <div className="flex min-w-0 items-center gap-2">
                <StatusIcon status={status} />
                <span className="truncate text-sm">{r.display}</span>
                {unverified ? (
                  <StatusBadge
                    status="warning"
                    variant="soft"
                    label="Unverified"
                    className="shrink-0"
                  />
                ) : null}
              </div>
              <div className="flex shrink-0 items-center gap-2 tabular-nums">
                <span className="text-sm font-medium">
                  {formatValueUnit(r.value, r.unit)}
                </span>
                <span className="hidden text-xs text-muted-foreground sm:inline">
                  ref {refText(r)}
                </span>
                {r.interpretation !== "N" ? (
                  <StatusBadge
                    status={status}
                    variant="soft"
                    label={interpLabel(r.interpretation)}
                  />
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
