/**
 * Deterministic mock reply generator for the chat surface. Used when
 * NEXT_PUBLIC_API_MOCK !== '0' (the default) so the page streams a realistic
 * grounded answer + tool-call step without a backend. No lib/mock edits — this
 * is a feature-local derived getter.
 */

import type { ChatStep } from "@/components/chat/types";

/** Mock mode is ON unless explicitly disabled with '0' (mirrors lib/api). */
export function isChatMock(): boolean {
  return process.env.NEXT_PUBLIC_API_MOCK !== "0";
}

interface MockReply {
  text: string;
  step: ChatStep;
}

/**
 * Derive a canned answer keyed off the prompt. The assistant is framed as
 * local-first and grounded in the user's own records; each reply names a
 * read-only tool call so the step-chip surface is exercised.
 */
export function deriveMockReply(prompt: string, model: string): MockReply {
  const p = prompt.toLowerCase();
  const suffix =
    "\n\n(Not medical advice — trends from your own records. Discuss decisions with a clinician.)";

  if (/(sleep|rem|deep|awake)/.test(p)) {
    return {
      text:
        "Over the last 14 nights you averaged about 6h 12m of total sleep with 83% efficiency. Deep sleep is trending down (~58 min last night vs a ~72 min baseline), while REM is stable. Your lowest-efficiency nights line up with elevated evening stress scores." +
        suffix,
      step: {
        id: "tool-sleep",
        label: "run_readonly_sql",
        state: "complete",
        detail: "sleep_stages · last 14 nights",
      },
    };
  }

  if (/(hrv|recovery|readiness|body battery)/.test(p)) {
    return {
      text:
        "Your readiness is 68/100 today, 4 points below your rolling baseline. HRV (rMSSD) is holding near 48 ms, but body battery drained faster than usual yesterday. This is a good day for a lighter aerobic session rather than a hard interval workout." +
        suffix,
      step: {
        id: "tool-readiness",
        label: "run_readonly_sql",
        state: "complete",
        detail: "derived.readiness + hrv_rmssd",
      },
    };
  }

  if (/(lab|cholesterol|ldl|hdl|vitamin|a1c|glucose|ferritin)/.test(p)) {
    return {
      text:
        "From your most recent panel: LDL (calc) is 112 mg/dL, just above the <100 target, and Vitamin D is low at 24 ng/mL (ref 30–100) — that result is still unverified/preliminary. Everything in your lipid and CMP panels is otherwise within range." +
        suffix,
      step: {
        id: "tool-labs",
        label: "query_labs",
        state: "complete",
        detail: "lipid + vitamin-d panels",
      },
    };
  }

  if (/(step|activity|workout|training|vo2)/.test(p)) {
    return {
      text:
        "You're averaging ~8,500 steps/day this week with a clear weekend peak. VO₂max is inching up (about +0.5 over 90 days). Your acute training load is slightly ahead of chronic, so recovery days are well-placed." +
        suffix,
      step: {
        id: "tool-activity",
        label: "run_readonly_sql",
        state: "complete",
        detail: "steps + vo2max · 7d",
      },
    };
  }

  return {
    text:
      `I'm your local-first health assistant (running on ${model}). I can summarize your Garmin metrics, sleep, activity, and lab panels — all grounded in your own records. Ask me about readiness, sleep quality, recent labs, or training load.` +
      suffix,
    step: {
      id: "tool-context",
      label: "load_context",
      state: "complete",
      detail: "today snapshot",
    },
  };
}
