"use client";

import { CircleCheck, Loader2, OctagonAlert, Wrench } from "lucide-react";

import { cn } from "@/lib/utils";
import type { ChatStep } from "@/components/chat/types";

/** A single tool-call / reasoning step chip rendered inside an assistant turn. */
export function StepChip({ step }: { step: ChatStep }) {
  const Icon =
    step.state === "running"
      ? Loader2
      : step.state === "error"
        ? OctagonAlert
        : CircleCheck;

  const tone =
    step.state === "running"
      ? "text-status-info"
      : step.state === "error"
        ? "text-status-critical"
        : "text-status-normal";

  return (
    <span
      className="inline-flex max-w-full items-center gap-1.5 rounded-md border border-border bg-muted/50 px-2 py-1 text-xs"
      title={step.detail}
    >
      <Wrench aria-hidden className="size-3 shrink-0 text-muted-foreground" />
      <span className="truncate font-medium">{step.label}</span>
      <Icon
        aria-label={step.state}
        className={cn(
          "size-3 shrink-0",
          tone,
          step.state === "running" && "animate-spin",
        )}
      />
      {step.detail ? (
        <span className="truncate text-muted-foreground">{step.detail}</span>
      ) : null}
    </span>
  );
}
