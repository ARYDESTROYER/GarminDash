"use client";

import { AlertCircle, MessageSquarePlus, Sparkles } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { Composer } from "@/components/chat/composer";
import { CrisisSafetyCard } from "@/components/chat/crisis-safety-card";
import { EgressConsent } from "@/components/chat/egress-consent";
import { ModelChannelBadge, modelLabel } from "@/components/chat/model-picker";
import {
  MessageList,
  MessageListSkeleton,
} from "@/components/chat/message-list";
import type { ChatTurn } from "@/components/chat/types";
import { useChatStream } from "@/components/chat/use-chat-stream";
import { StatusBadge } from "@/components/status";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useModels } from "@/lib/queries";
import type { ModelInfo } from "@/lib/types";

const SUGGESTIONS = [
  "How did I sleep this week?",
  "What's my readiness today?",
  "Summarize my latest labs",
  "Is my training load balanced?",
];

function EmptyState({
  onPick,
  disabled,
}: {
  onPick: (q: string) => void;
  disabled?: boolean;
}) {
  return (
    <div className="flex flex-col items-center gap-4 py-10 text-center">
      <div className="flex size-12 items-center justify-center rounded-full bg-muted">
        <Sparkles className="size-6 text-status-info" aria-hidden />
      </div>
      <div className="space-y-1">
        <p className="text-base font-semibold">
          Ask about your own health data
        </p>
        <p className="mx-auto max-w-md text-sm text-muted-foreground">
          A local-first assistant grounded in your Garmin metrics, sleep,
          activity, and lab records. Nothing leaves this device on the local
          model.
        </p>
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        {SUGGESTIONS.map((s) => (
          <Button
            key={s}
            variant="outline"
            size="sm"
            disabled={disabled}
            onClick={() => onPick(s)}
            className="gap-1.5"
          >
            <MessageSquarePlus aria-hidden />
            {s}
          </Button>
        ))}
      </div>
    </div>
  );
}

function ErrorState({ message }: { message: string }) {
  return (
    <div className="flex flex-col items-center gap-3 rounded-lg border border-status-critical/40 bg-status-critical/5 py-8 text-center">
      <AlertCircle className="size-8 text-status-critical" aria-hidden />
      <div className="space-y-1">
        <div className="flex justify-center">
          <StatusBadge status="critical" label="Model unavailable" />
        </div>
        <p className="max-w-md px-4 text-sm text-muted-foreground">
          Could not load the available assistant models. {message}
        </p>
      </div>
    </div>
  );
}

export function ChatPanel() {
  const modelsQuery = useModels();
  const models: ModelInfo[] = useMemo(
    () => modelsQuery.data?.models ?? [],
    [modelsQuery.data],
  );
  const defaultAlias = modelsQuery.data?.default;

  const [model, setModel] = useState<string>("");
  const [input, setInput] = useState("");
  // Session-scoped set of cloud aliases the user has already consented to.
  const [consented, setConsented] = useState<Set<string>>(new Set());
  // A cloud alias awaiting egress consent (selected but not yet confirmed).
  const [pendingModel, setPendingModel] = useState<ModelInfo | null>(null);

  const { turns, isStreaming, error, send } = useChatStream();

  // Seed the registry's default alias (falling back to any local) once loaded.
  useEffect(() => {
    if (!model && models.length > 0) {
      const preferred =
        models.find((m) => m.alias === defaultAlias) ??
        models.find((m) => m.local) ??
        models[0];
      if (preferred) setModel(preferred.alias);
    }
  }, [model, models, defaultAlias]);

  const scrollRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [turns]);

  const activeModel = models.find((m) => m.alias === model);

  function requestModel(alias: string) {
    const target = models.find((m) => m.alias === alias);
    if (!target) return;
    if (target.requires_consent && !consented.has(alias)) {
      setPendingModel(target);
      return;
    }
    setModel(alias);
  }

  function confirmEgress() {
    if (!pendingModel) return;
    setConsented((prev) => new Set(prev).add(pendingModel.alias));
    setModel(pendingModel.alias);
    setPendingModel(null);
  }

  function handleSubmit(text?: string) {
    const content = (text ?? input).trim();
    if (!content || !model || isStreaming) return;
    void send(content, model);
    setInput("");
  }

  // ---- states ----
  if (modelsQuery.isPending) {
    return (
      <div className="space-y-4">
        <MessageListSkeleton />
      </div>
    );
  }

  if (modelsQuery.isError) {
    return (
      <ErrorState
        message={
          modelsQuery.error instanceof Error
            ? modelsQuery.error.message
            : "Unknown error."
        }
      />
    );
  }

  const isEmpty = turns.length === 0;

  return (
    <div className="flex h-[calc(100dvh-11rem)] min-h-[28rem] flex-col gap-3">
      {/* Active-channel + safety strip */}
      <div className="flex flex-wrap items-center gap-2">
        {activeModel ? (
          <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            Answering with
            <span className="font-medium text-foreground">
              {modelLabel(activeModel)}
            </span>
            <ModelChannelBadge model={activeModel} />
          </span>
        ) : null}
        <StatusBadge
          status="info"
          label="Read-only tools"
          variant="soft"
          className="ml-auto"
        />
      </div>

      {pendingModel ? (
        <EgressConsent
          model={pendingModel}
          onConfirm={confirmEgress}
          onCancel={() => setPendingModel(null)}
        />
      ) : null}

      {/* Thread */}
      <ScrollArea className="flex-1 rounded-lg border border-border bg-background">
        <div ref={scrollRef} className="h-full">
          <div className="space-y-4 p-4">
            {isEmpty ? (
              <>
                <EmptyState
                  onPick={(q) => handleSubmit(q)}
                  disabled={isStreaming}
                />
                <CrisisSafetyCard />
              </>
            ) : (
              <>
                <MessageList turns={turns as ChatTurn[]} models={models} />
                {error ? (
                  <p className="flex items-center gap-1.5 text-xs text-status-critical">
                    <AlertCircle aria-hidden className="size-3.5" />
                    {error}
                  </p>
                ) : null}
              </>
            )}
          </div>
        </div>
      </ScrollArea>

      {/* Composer */}
      <Composer
        value={input}
        onChange={setInput}
        onSubmit={() => handleSubmit()}
        models={models}
        model={model}
        onModelChange={requestModel}
        disabled={isStreaming || !model}
        isStreaming={isStreaming}
      />
      <p className="text-micro text-center text-muted-foreground">
        The assistant runs a crisis short-circuit before any model call and
        surfaces human help lines instead of clinical advice.
      </p>
    </div>
  );
}
