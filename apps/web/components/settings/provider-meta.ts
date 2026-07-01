/**
 * Display metadata for the LLM providers surfaced across the Settings page.
 * Derived here (not in lib/mock) so the page can render friendly names/hosts
 * for any provider key returned by GET /api/settings/consent or egress events.
 */

export interface ProviderMeta {
  label: string;
  /** Egress host contacted when this provider is used, if any. */
  host: string | null;
  /** True for on-device inference that never leaves the machine. */
  isLocal: boolean;
  blurb: string;
}

const PROVIDER_META: Record<string, ProviderMeta> = {
  ollama: {
    label: "Ollama (local)",
    host: null,
    isLocal: true,
    blurb: "On-device inference. Data never leaves this machine.",
  },
  local: {
    label: "Local",
    host: null,
    isLocal: true,
    blurb: "On-device inference. Data never leaves this machine.",
  },
  anthropic: {
    label: "Claude (Anthropic)",
    host: "api.anthropic.com",
    isLocal: false,
    blurb: "Prompts are sent to Anthropic's API when enabled.",
  },
  openai: {
    label: "OpenAI",
    host: "api.openai.com",
    isLocal: false,
    blurb: "Prompts are sent to OpenAI's API when enabled.",
  },
};

export function providerMeta(provider: string): ProviderMeta {
  return (
    PROVIDER_META[provider] ?? {
      label: provider,
      host: null,
      isLocal: false,
      blurb: "Third-party provider.",
    }
  );
}
