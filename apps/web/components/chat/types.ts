/**
 * Chat-feature-local types. These extend the shared ChatMessage contract
 * (lib/types.ts) with the streaming/tool-call surface the UI renders. Kept in
 * this feature folder so shared files are never edited.
 */

import type { ChatMessage } from "@/lib/types";

/** Lifecycle of a single tool call / reasoning step chip. */
export type ChatStepState =
  | "running"
  | "complete"
  | "error";

/** A tool-call or reasoning step surfaced inline in an assistant turn. */
export interface ChatStep {
  id: string;
  /** Tool name, e.g. "run_readonly_sql" or a reasoning label. */
  label: string;
  state: ChatStepState;
  /** Short human summary of what the step did (input/output preview). */
  detail?: string;
}

/** Streaming status of an assistant turn as it renders token-by-token. */
export type StreamStatus = "streaming" | "done" | "error";

/**
 * A rendered chat turn. Mirrors the shared ChatMessage but carries the extra
 * fields the UI needs (steps, streaming status, model used).
 */
export interface ChatTurn extends ChatMessage {
  /** Inline tool-call / step chips for assistant turns. */
  steps?: ChatStep[];
  /** Streaming lifecycle for assistant turns (undefined for user turns). */
  status?: StreamStatus;
  /** Alias of the model that produced an assistant turn. */
  model?: string;
  /** True when this assistant turn was short-circuited by crisis safety. */
  safety?: boolean;
}
