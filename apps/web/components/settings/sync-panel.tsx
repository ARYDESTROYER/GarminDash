"use client";

import { RefreshCw } from "lucide-react";
import type { ReactNode } from "react";

import { SectionCard } from "@/components/settings/section-card";
import { PanelError } from "@/components/settings/states";
import { StatusBadge } from "@/components/status";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate, formatDateTime, formatRelative } from "@/lib/format";
import { useSyncState } from "@/lib/queries";
import type { StatusLevel, SyncState } from "@/lib/types";

const SOURCE_LABELS: Record<string, string> = {
  connect_api: "Garmin Connect API",
  gdpr_export: "GDPR export",
  lab_pdf: "Lab PDF import",
  manual: "Manual entry",
};

/** Overall health of the sync worker, as a status channel. */
function syncStatus(s: SyncState): { level: StatusLevel; label: string } {
  if (s.circuit_open) return { level: "critical", label: "Circuit open" };
  if (s.last_sync_status !== "ok") {
    return { level: "warning", label: s.last_sync_status };
  }
  return { level: "normal", label: "Healthy" };
}

function Field({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium">{children}</dd>
    </div>
  );
}

export function SyncPanel() {
  const { data, isPending, isError, refetch } = useSyncState();

  return (
    <SectionCard
      icon={RefreshCw}
      title="Sync state"
      description="Ingest watermark and health of the daily Garmin sync worker."
      action={
        data ? (
          (() => {
            const s = syncStatus(data);
            return <StatusBadge status={s.level} label={s.label} />;
          })()
        ) : null
      }
    >
      {isError ? (
        <div className="space-y-2">
          <PanelError message="Couldn't load sync state." />
          <button
            type="button"
            onClick={() => void refetch()}
            className="text-xs font-medium text-status-info underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Retry
          </button>
        </div>
      ) : isPending ? (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="space-y-1.5">
              <Skeleton className="h-3 w-16" />
              <Skeleton className="h-4 w-24" />
            </div>
          ))}
        </div>
      ) : (
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <Field label="Source">
            {SOURCE_LABELS[data.source] ?? data.source}
          </Field>
          <Field label="Watermark">{formatDate(data.watermark_date)}</Field>
          <Field label="Last sync">
            <span title={formatDateTime(data.last_sync_at)}>
              {formatRelative(data.last_sync_at)}
            </span>
          </Field>
          <Field label="Circuit breaker">
            {data.circuit_open ? (
              <StatusBadge status="critical" label="Open" variant="soft" />
            ) : (
              <StatusBadge status="normal" label="Closed" variant="soft" />
            )}
          </Field>
        </dl>
      )}
    </SectionCard>
  );
}
