"use client";

/**
 * Compact KPI strip above the labs table: total analytes, out-of-range count,
 * and the preliminary (needs-review) queue size. Each carries the status
 * channel (color + icon + text). Renders skeletons while loading.
 */

import { ClipboardList, FlaskConical, TriangleAlert } from "lucide-react";

import { StatusBadge } from "@/components/status";
import { Skeleton } from "@/components/ui/skeleton";
import { useLabs } from "@/lib/queries";
import { isOutOfRange, isPreliminary } from "@/components/labs/lib";

function Stat({
  icon: Icon,
  label,
  value,
  hint,
}: {
  icon: typeof FlaskConical;
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
}) {
  return (
    <div className="card-interactive flex items-center gap-3 rounded-lg border border-border bg-card px-4 py-3">
      <Icon aria-hidden className="size-5 text-muted-foreground" />
      <div className="min-w-0">
        <div className="text-xs text-muted-foreground">{label}</div>
        <div className="flex items-center gap-2">
          <span className="text-lg font-semibold tabular-nums">{value}</span>
          {hint}
        </div>
      </div>
    </div>
  );
}

export function LabsSummary() {
  const { data, isLoading } = useLabs();

  if (isLoading) {
    return (
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {Array.from({ length: 3 }).map((_, i) => (
          <Skeleton key={i} className="h-[68px] w-full" />
        ))}
      </div>
    );
  }

  const rows = data?.results ?? [];
  const outOfRange = rows.filter((r) =>
    isOutOfRange(r.value, r.ref_low, r.ref_high),
  ).length;
  const preliminary = rows.filter(isPreliminary).length;

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
      <Stat icon={FlaskConical} label="Analytes" value={rows.length} />
      <Stat
        icon={TriangleAlert}
        label="Out of reference range"
        value={outOfRange}
        hint={
          outOfRange > 0 ? (
            <StatusBadge status="warning" label="Review" variant="soft" />
          ) : (
            <StatusBadge status="normal" label="All in range" variant="soft" />
          )
        }
      />
      <Stat
        icon={ClipboardList}
        label="Preliminary (needs verify)"
        value={preliminary}
        hint={
          preliminary > 0 ? (
            <StatusBadge status="warning" label="Queue" variant="soft" />
          ) : (
            <StatusBadge status="normal" label="Clear" variant="soft" />
          )
        }
      />
    </div>
  );
}
