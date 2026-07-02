"use client";

import { Cloud, ShieldAlert, X } from "lucide-react";

import { modelLabel } from "@/components/chat/model-picker";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { ModelInfo } from "@/lib/types";

interface EgressConsentProps {
  model: ModelInfo;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Known provider → API host, for the "your data goes here" disclosure. */
const PROVIDER_HOSTS: Record<string, string> = {
  anthropic: "api.anthropic.com",
  openai: "api.openai.com",
};

/**
 * Egress-consent confirmation surface. Shown when a cloud model is picked and
 * the user has not yet consented for this session. No prompt leaves the device
 * until this is explicitly confirmed (BUILD_CONTRACT: cloud egress only through
 * the LLM gateway's consent gate).
 */
export function EgressConsent({
  model,
  onConfirm,
  onCancel,
}: EgressConsentProps) {
  const host = PROVIDER_HOSTS[model.provider] ?? `the ${model.provider} API`;

  return (
    <Card className="border-status-warning/60 bg-status-warning/5">
      <CardContent className="flex flex-col gap-3 p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2">
            <ShieldAlert aria-hidden className="size-5 text-status-warning" />
            <div>
              <p className="text-sm font-semibold">Confirm cloud egress</p>
              <p className="text-xs text-muted-foreground">
                {modelLabel(model)} is a third-party cloud model.
              </p>
            </div>
          </div>
          <StatusBadge status="warning" label="Egress" />
        </div>

        <p className="text-sm text-muted-foreground">
          Continuing sends your messages (and any records the assistant
          retrieves) to{" "}
          <span className="inline-flex items-center gap-1 font-medium text-foreground">
            <Cloud aria-hidden className="size-3.5" />
            {host}
          </span>
          . Your data leaves this device. Choose the local model to keep
          everything on-device.
        </p>

        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={onConfirm} className="gap-1.5">
            <Cloud aria-hidden />
            Consent &amp; use {modelLabel(model)}
          </Button>
          <Button size="sm" variant="ghost" onClick={onCancel} className="gap-1.5">
            <X aria-hidden />
            Keep local model
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
