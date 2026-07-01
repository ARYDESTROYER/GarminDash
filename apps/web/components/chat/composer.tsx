"use client";

import { Loader2, SendHorizonal } from "lucide-react";
import { useRef } from "react";

import { ModelPicker } from "@/components/chat/model-picker";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { ModelAlias } from "@/lib/types";

interface ComposerProps {
  value: string;
  onChange: (v: string) => void;
  onSubmit: () => void;
  models: ModelAlias[];
  model: string;
  onModelChange: (alias: string) => void;
  disabled?: boolean;
  isStreaming?: boolean;
}

/** Input box + in-conversation model picker + send. Enter submits, Shift+Enter newlines. */
export function Composer({
  value,
  onChange,
  onSubmit,
  models,
  model,
  onModelChange,
  disabled,
  isStreaming,
}: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
      className="rounded-lg border border-border bg-card p-2 shadow-sm focus-within:ring-2 focus-within:ring-ring"
    >
      <label htmlFor="chat-input" className="sr-only">
        Message the assistant
      </label>
      <textarea
        id="chat-input"
        ref={textareaRef}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            onSubmit();
          }
        }}
        rows={2}
        placeholder="Ask about your readiness, sleep, labs, or training load…"
        className={cn(
          "max-h-40 min-h-[2.5rem] w-full resize-none bg-transparent px-2 py-1.5 text-sm",
          "placeholder:text-muted-foreground focus-visible:outline-none",
        )}
      />
      <div className="flex items-center justify-between gap-2 pt-1">
        <ModelPicker
          models={models}
          value={model}
          onChange={onModelChange}
          disabled={isStreaming}
        />
        <Button
          type="submit"
          size="sm"
          disabled={disabled || !value.trim()}
          className="h-8 gap-1.5"
        >
          {isStreaming ? (
            <Loader2 aria-hidden className="animate-spin" />
          ) : (
            <SendHorizonal aria-hidden />
          )}
          Send
        </Button>
      </div>
    </form>
  );
}
