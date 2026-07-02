"use client";

import { Bot, Cloud, HardDrive, User } from "lucide-react";

import { CrisisSafetyCard } from "@/components/chat/crisis-safety-card";
import { StepChip } from "@/components/chat/step-chip";
import type { ChatTurn } from "@/components/chat/types";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { modelLabel } from "@/components/chat/model-picker";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { ModelInfo } from "@/lib/types";

function ModelTag({ alias, models }: { alias?: string; models: ModelInfo[] }) {
  if (!alias) return null;
  const model = models.find((m) => m.alias === alias);
  if (!model) return null;
  return (
    <Badge variant="outline" className="text-micro gap-1">
      {model.local ? (
        <HardDrive aria-hidden className="text-status-normal" />
      ) : (
        <Cloud aria-hidden className="text-status-warning" />
      )}
      {modelLabel(model)}
    </Badge>
  );
}

function MessageRow({
  turn,
  models,
}: {
  turn: ChatTurn;
  models: ModelInfo[];
}) {
  const isUser = turn.role === "user";

  if (turn.safety) {
    return (
      <div className="flex justify-start">
        <div className="w-full max-w-2xl">
          <CrisisSafetyCard inline />
        </div>
      </div>
    );
  }

  return (
    <div className={cn("flex gap-3", isUser ? "flex-row-reverse" : "flex-row")}>
      <div
        aria-hidden
        className={cn(
          "flex size-8 shrink-0 items-center justify-center rounded-full border border-border",
          isUser ? "bg-primary text-primary-foreground" : "bg-muted",
        )}
      >
        {isUser ? <User className="size-4" /> : <Bot className="size-4" />}
      </div>
      <div
        className={cn(
          "flex min-w-0 max-w-2xl flex-col gap-1.5",
          isUser ? "items-end" : "items-start",
        )}
      >
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">
            {isUser ? "You" : "Assistant"}
          </span>
          {!isUser ? <ModelTag alias={turn.model} models={models} /> : null}
          {turn.createdAt ? (
            <span className="tabular-nums">
              {formatDateTime(turn.createdAt)}
            </span>
          ) : null}
        </div>

        {turn.steps && turn.steps.length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {turn.steps.map((s) => (
              <StepChip key={s.id} step={s} />
            ))}
          </div>
        ) : null}

        <div
          className={cn(
            "whitespace-pre-wrap rounded-lg px-3 py-2 text-sm leading-relaxed",
            isUser
              ? "bg-primary text-primary-foreground"
              : "border border-border bg-card",
          )}
        >
          {turn.content}
          {turn.status === "streaming" ? (
            <span
              aria-label="streaming"
              className="ml-0.5 inline-block h-4 w-1.5 translate-y-0.5 animate-pulse rounded-sm bg-current align-baseline"
            />
          ) : null}
          {turn.status === "streaming" && turn.content === "" ? (
            <span className="sr-only">Assistant is typing…</span>
          ) : null}
        </div>
      </div>
    </div>
  );
}

/** Loading skeleton for the message thread. */
export function MessageListSkeleton() {
  return (
    <div className="space-y-6" aria-hidden>
      {[0, 1, 2].map((i) => (
        <div
          key={i}
          className={cn("flex gap-3", i % 2 === 1 ? "flex-row-reverse" : "")}
        >
          <Skeleton className="size-8 shrink-0 rounded-full" />
          <div className="w-full max-w-md space-y-2">
            <Skeleton className="h-3 w-24" />
            <Skeleton className="h-16 w-full rounded-lg" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function MessageList({
  turns,
  models,
}: {
  turns: ChatTurn[];
  models: ModelInfo[];
}) {
  return (
    <div className="space-y-6">
      {turns.map((turn) => (
        <MessageRow key={turn.id} turn={turn} models={models} />
      ))}
    </div>
  );
}
