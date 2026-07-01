"use client";

import { RefreshCw } from "lucide-react";

import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/status";
import { useSyncState } from "@/lib/queries";
import { formatDate, formatRelative } from "@/lib/format";
import type { StatusLevel, SyncState } from "@/lib/types";

function syncStatus(state: SyncState): { level: StatusLevel; label: string } {
  if (state.circuit_open)
    return { level: "critical", label: "Circuit open" };
  if (state.last_sync_status !== "ok")
    return { level: "warning", label: state.last_sync_status };
  return { level: "normal", label: "Synced" };
}

/** Compact sync-state + last-sync indicator for the page header actions slot. */
export function SyncIndicator() {
  const { data, isPending, isError } = useSyncState();

  if (isPending) {
    return <Skeleton className="h-7 w-40" />;
  }

  if (isError || !data) {
    return <StatusBadge status="critical" variant="soft" label="Sync unknown" />;
  }

  const { level, label } = syncStatus(data);

  return (
    <div className="flex items-center gap-2 text-xs text-muted-foreground">
      <RefreshCw aria-hidden className="size-3.5" />
      <span className="hidden sm:inline">
        {data.source} · watermark {formatDate(data.watermark_date)} · synced{" "}
        <span title={data.last_sync_at}>{formatRelative(data.last_sync_at)}</span>
      </span>
      <StatusBadge status={level} variant="soft" label={label} />
    </div>
  );
}
