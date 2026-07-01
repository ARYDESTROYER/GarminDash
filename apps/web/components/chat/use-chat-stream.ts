"use client";

/**
 * Chat streaming controller. In mock mode (NEXT_PUBLIC_API_MOCK !== '0', the
 * default) it simulates token-by-token streaming plus a tool-call step from a
 * deterministic canned reply so the whole page renders without a backend. With
 * a real backend it POSTs to /api/chat and consumes the SSE token stream.
 *
 * Kept in the chat feature folder — lib/* is not edited.
 */

import { useCallback, useRef, useState } from "react";

import { deriveMockReply, isChatMock } from "@/components/chat/mock-reply";
import { crisisShortCircuit } from "@/components/chat/safety";
import type { ChatStep, ChatTurn } from "@/components/chat/types";
import type { ChatMessage } from "@/lib/types";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000";

let idCounter = 0;
function nextId(prefix: string): string {
  idCounter += 1;
  return `${prefix}-${Date.now().toString(36)}-${idCounter}`;
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export interface UseChatStream {
  turns: ChatTurn[];
  isStreaming: boolean;
  error: string | null;
  send: (text: string, model: string) => Promise<void>;
  reset: () => void;
}

export function useChatStream(initial: ChatTurn[] = []): UseChatStream {
  const [turns, setTurns] = useState<ChatTurn[]>(initial);
  const [isStreaming, setIsStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const turnsRef = useRef<ChatTurn[]>(initial);

  const commit = useCallback((next: ChatTurn[]) => {
    turnsRef.current = next;
    setTurns(next);
  }, []);

  const patchAssistant = useCallback(
    (id: string, patch: Partial<ChatTurn>) => {
      const next = turnsRef.current.map((t) =>
        t.id === id ? { ...t, ...patch } : t,
      );
      commit(next);
    },
    [commit],
  );

  const reset = useCallback(() => {
    setError(null);
    commit([]);
  }, [commit]);

  const send = useCallback(
    async (text: string, model: string) => {
      const trimmed = text.trim();
      if (!trimmed || isStreaming) return;
      setError(null);

      const userTurn: ChatTurn = {
        id: nextId("user"),
        role: "user",
        content: trimmed,
        createdAt: new Date().toISOString(),
      };

      // Crisis short-circuit: never call any model on a crisis message.
      if (crisisShortCircuit(trimmed)) {
        commit([
          ...turnsRef.current,
          userTurn,
          {
            id: nextId("safety"),
            role: "assistant",
            content: "",
            createdAt: new Date().toISOString(),
            safety: true,
            status: "done",
          },
        ]);
        return;
      }

      const assistantId = nextId("assistant");
      const assistantTurn: ChatTurn = {
        id: assistantId,
        role: "assistant",
        content: "",
        createdAt: new Date().toISOString(),
        model,
        status: "streaming",
        steps: [],
      };

      commit([...turnsRef.current, userTurn, assistantTurn]);
      setIsStreaming(true);

      const history: ChatMessage[] = turnsRef.current
        .filter((t) => !t.safety)
        .map((t) => ({ id: t.id, role: t.role, content: t.content }));

      try {
        if (isChatMock()) {
          await runMockStream(trimmed, model, (patch) =>
            patchAssistant(assistantId, patch),
            () => turnsRef.current.find((t) => t.id === assistantId),
          );
        } else {
          await runSseStream(history, model, assistantId, patchAssistant, () =>
            turnsRef.current.find((t) => t.id === assistantId),
          );
        }
        patchAssistant(assistantId, { status: "done" });
      } catch (e) {
        const message = e instanceof Error ? e.message : "Stream failed";
        setError(message);
        patchAssistant(assistantId, { status: "error" });
      } finally {
        setIsStreaming(false);
      }
    },
    [commit, isStreaming, patchAssistant],
  );

  return { turns, isStreaming, error, send, reset };
}

// ---------------------------------------------------------------------------
// Mock stream: canned reply + a simulated tool-call step.
// ---------------------------------------------------------------------------

async function runMockStream(
  prompt: string,
  model: string,
  patch: (p: Partial<ChatTurn>) => void,
  current: () => ChatTurn | undefined,
): Promise<void> {
  const { text, step } = deriveMockReply(prompt, model);

  // Surface the tool-call step: running -> complete.
  const runningStep: ChatStep = { ...step, state: "running" };
  patch({ steps: [runningStep] });
  await sleep(450);
  patch({ steps: [{ ...step, state: "complete" }] });
  await sleep(250);

  // Stream the reply word-by-word.
  const words = text.split(/(\s+)/);
  let acc = "";
  for (const w of words) {
    acc += w;
    patch({ content: acc });
    // eslint-disable-next-line no-await-in-loop
    await sleep(18);
  }
  void current;
}

// ---------------------------------------------------------------------------
// Real SSE stream from POST /api/chat.
// ---------------------------------------------------------------------------

async function runSseStream(
  messages: ChatMessage[],
  model: string,
  assistantId: string,
  patchAssistant: (id: string, patch: Partial<ChatTurn>) => void,
  current: () => ChatTurn | undefined,
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/chat`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ messages, model }),
  });
  if (!res.ok || !res.body) {
    throw new Error(`Chat API failed: ${res.status} ${res.statusText}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let acc = "";

  const flushEvent = (raw: string) => {
    const dataLines = raw
      .split("\n")
      .filter((l) => l.startsWith("data:"))
      .map((l) => l.slice(5).trim());
    if (dataLines.length === 0) return;
    const payload = dataLines.join("\n");
    if (payload === "[DONE]") return;

    try {
      const evt = JSON.parse(payload) as {
        type?: string;
        text?: string;
        delta?: string;
        step?: ChatStep;
      };
      if (evt.type === "step" && evt.step) {
        const existing = current()?.steps ?? [];
        const merged = [
          ...existing.filter((s) => s.id !== evt.step!.id),
          evt.step,
        ];
        patchAssistant(assistantId, { steps: merged });
      } else {
        const chunk = evt.delta ?? evt.text ?? "";
        acc += chunk;
        patchAssistant(assistantId, { content: acc });
      }
    } catch {
      // Plain-text token payloads.
      acc += payload;
      patchAssistant(assistantId, { content: acc });
    }
  };

  for (;;) {
    // eslint-disable-next-line no-await-in-loop
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep: number;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const raw = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      flushEvent(raw);
    }
  }
  if (buffer.trim()) flushEvent(buffer);
}
