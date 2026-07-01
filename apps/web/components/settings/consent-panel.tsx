"use client";

import { CloudOff, Lock, ShieldCheck, Upload } from "lucide-react";
import * as React from "react";

import { SectionCard } from "@/components/settings/section-card";
import { PanelEmpty, PanelError } from "@/components/settings/states";
import { providerMeta } from "@/components/settings/provider-meta";
import { ToggleSwitch } from "@/components/settings/toggle-switch";
import { StatusBadge } from "@/components/status";
import { Skeleton } from "@/components/ui/skeleton";
import { useConsent, useUpdateConsent } from "@/lib/queries";
import type { ConsentEntry } from "@/lib/types";
import { cn } from "@/lib/utils";

function ConsentRowSkeleton() {
  return (
    <div className="flex items-center justify-between gap-4 py-3">
      <div className="space-y-1.5">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-3 w-56" />
      </div>
      <Skeleton className="h-5 w-9 rounded-full" />
    </div>
  );
}

export function ConsentPanel() {
  const { data, isPending, isError, refetch } = useConsent();
  const update = useUpdateConsent();

  // Track which provider is mid-flight so we can disable just that toggle.
  const [pendingProvider, setPendingProvider] = React.useState<string | null>(
    null,
  );

  const toggle = (entry: ConsentEntry, next: boolean) => {
    if (!data) return;
    const merged = data.map((e) =>
      e.provider === entry.provider ? { ...e, opted_in: next } : e,
    );
    setPendingProvider(entry.provider);
    update.mutate(merged, {
      onSettled: () => setPendingProvider(null),
    });
  };

  return (
    <SectionCard
      icon={ShieldCheck}
      title="Provider consent"
      description="Local inference is always on. Cloud providers are opt-in and off by default."
      action={
        update.isError ? (
          <StatusBadge status="critical" label="Save failed" variant="soft" />
        ) : null
      }
    >
      {isError ? (
        <div className="space-y-2">
          <PanelError message="Couldn't load consent settings." />
          <button
            type="button"
            onClick={() => void refetch()}
            className="text-xs font-medium text-status-info underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Retry
          </button>
        </div>
      ) : isPending ? (
        <div className="divide-y divide-border">
          <ConsentRowSkeleton />
          <ConsentRowSkeleton />
          <ConsentRowSkeleton />
        </div>
      ) : data.length === 0 ? (
        <PanelEmpty>No providers configured.</PanelEmpty>
      ) : (
        <ul className="divide-y divide-border">
          {data.map((entry) => {
            const meta = providerMeta(entry.provider);
            const locked = meta.isLocal;
            const rowPending = pendingProvider === entry.provider;
            const labelId = `consent-${entry.provider}`;
            return (
              <li
                key={entry.provider}
                className="flex items-center justify-between gap-4 py-3"
              >
                <div className="min-w-0 space-y-1">
                  <div className="flex items-center gap-2">
                    <span id={labelId} className="text-sm font-medium">
                      {meta.label}
                    </span>
                    {locked ? (
                      <StatusBadge
                        status="normal"
                        label="Local only"
                        variant="soft"
                      />
                    ) : entry.opted_in ? (
                      <StatusBadge
                        status="info"
                        label="Egress on"
                        variant="soft"
                      />
                    ) : (
                      <StatusBadge
                        status="warning"
                        label="Off"
                        variant="soft"
                      />
                    )}
                  </div>
                  <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                    {meta.isLocal ? (
                      <Lock aria-hidden className="size-3" />
                    ) : entry.opted_in ? (
                      <Upload aria-hidden className="size-3" />
                    ) : (
                      <CloudOff aria-hidden className="size-3" />
                    )}
                    <span className="truncate">
                      {meta.blurb}
                      {meta.host ? ` (${meta.host})` : ""}
                    </span>
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {rowPending ? (
                    <span className="text-[10px] uppercase tracking-wide text-muted-foreground">
                      Saving…
                    </span>
                  ) : null}
                  <ToggleSwitch
                    aria-labelledby={labelId}
                    checked={locked ? true : entry.opted_in}
                    disabled={locked || rowPending}
                    onCheckedChange={(next) => toggle(entry, next)}
                    className={cn(locked && "opacity-70")}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </SectionCard>
  );
}
