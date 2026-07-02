"use client";

import { Cloud, Cpu, Layers } from "lucide-react";

import { SectionCard } from "@/components/settings/section-card";
import { PanelEmpty, PanelError } from "@/components/settings/states";
import { StatusBadge } from "@/components/status";
import { Skeleton } from "@/components/ui/skeleton";
import { useModels } from "@/lib/queries";

export function ModelRegistryPanel() {
  const { data, isPending, isError, refetch } = useModels();
  const models = data?.models ?? [];

  return (
    <SectionCard
      icon={Layers}
      title="Model registry"
      description="Aliases available to the chat router. Local models are the default."
    >
      {isError ? (
        <div className="space-y-2">
          <PanelError message="Couldn't load the model registry." />
          <button
            type="button"
            onClick={() => void refetch()}
            className="text-xs font-medium text-status-info underline-offset-2 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Retry
          </button>
        </div>
      ) : isPending ? (
        <div className="space-y-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-11 w-full" />
          ))}
        </div>
      ) : models.length === 0 ? (
        <PanelEmpty>No models registered.</PanelEmpty>
      ) : (
        <ul className="space-y-2">
          {models.map((m) => (
            <li
              key={m.alias}
              className="flex items-center justify-between gap-3 rounded-md border border-border px-3 py-2"
            >
              <div className="flex min-w-0 items-center gap-2.5">
                {m.local ? (
                  <Cpu
                    aria-hidden
                    className="size-4 shrink-0 text-status-normal"
                  />
                ) : (
                  <Cloud
                    aria-hidden
                    className="size-4 shrink-0 text-status-info"
                  />
                )}
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{m.model}</p>
                  <p className="truncate font-mono text-xs text-muted-foreground">
                    {m.alias} · {m.provider}
                    {m.alias === data.default ? " · default" : ""}
                  </p>
                </div>
              </div>
              {m.requires_consent ? (
                <StatusBadge status="info" label="Egress" variant="soft" />
              ) : (
                <StatusBadge status="normal" label="On-device" variant="soft" />
              )}
            </li>
          ))}
        </ul>
      )}
    </SectionCard>
  );
}
