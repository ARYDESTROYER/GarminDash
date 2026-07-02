"""Model registry — alias -> :class:`ModelSpec` (ARCHITECTURE.md §8.2, design/llm.md).

PURE, import-clean module (``garmindash.config`` is imported lazily inside
:func:`get_model` only). The registry maps a stable internal *alias* to the
concrete provider model string, api_base, key env var, and capability/egress
flags. The default alias resolves to a **local, non-egress** Ollama model
(``ollama_chat/qwen3:32b``); cloud entries (Anthropic, OpenAI) are opt-in and are
flagged ``is_egress=True``.

:data:`MODEL_REGISTRY` holds the *static defaults*; :func:`get_model` overlays
runtime :class:`~garmindash.config.Settings` on top (``ollama_host``,
``llm_local_model``, ``anthropic_model``, ``anthropic_model_high``,
``openai_model``) so env/.env config actually flows through — nothing
host-specific is baked in. Capability/egress flags are NEVER settings-driven.

Model IDs are pinned as constants with NO date suffixes — Anthropic aliases 404
when a date suffix is sent (design/llm.md). ``is_egress`` is derived from the
provider, never from the base URL.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from garmindash.config import Settings

# --- Provider model-string prefixes (LiteLLM routing) --------------------------
# LiteLLM selects the provider from the model-string prefix. Never use bare
# ``ollama/`` for chat — use ``ollama_chat/`` so requests hit ``/api/chat``.
_OLLAMA_PREFIX = "ollama_chat/"
_ANTHROPIC_PREFIX = "anthropic/"
_OPENAI_PREFIX = "openai/"

# Default local Ollama endpoint (design/llm.md).
DEFAULT_OLLAMA_API_BASE = "http://localhost:11434"

# Default alias resolved by :func:`get_default_alias` / callers.
DEFAULT_ALIAS = "local-qwen"


@dataclass(frozen=True, slots=True)
class ModelSpec:
    """A single resolvable model entry.

    Attributes:
        alias: Stable internal name callers pass around (e.g. ``"local-qwen"``).
        model: LiteLLM model string incl. provider prefix (e.g. ``ollama_chat/qwen3:32b``).
        api_base: Base URL for the provider, or ``None`` to use the SDK default.
        api_key_env: Environment variable holding the API key, or ``None`` for local.
        is_local: ``True`` when the model runs on-device (never leaves the machine).
        is_egress: ``True`` when a call sends data off-device (gates the consent check).
        supports_tools: Native tool/function-calling capability.
        supports_vision: Image input capability.
        context_window: Max context window in tokens.
    """

    alias: str
    model: str
    api_base: str | None = None
    api_key_env: str | None = None
    is_local: bool = False
    is_egress: bool = False
    supports_tools: bool = True
    supports_vision: bool = False
    context_window: int = 8192

    @property
    def provider(self) -> str:
        """Provider identifier derived from the model-string prefix."""
        head, _, _ = self.model.partition("/")
        return head

    def with_api_base(self, api_base: str) -> ModelSpec:
        """Return a copy overriding ``api_base`` (e.g. from settings)."""
        return replace(self, api_base=api_base)


def _local(
    alias: str,
    model_id: str,
    *,
    context_window: int,
    supports_vision: bool = False,
    api_base: str = DEFAULT_OLLAMA_API_BASE,
) -> ModelSpec:
    return ModelSpec(
        alias=alias,
        model=f"{_OLLAMA_PREFIX}{model_id}",
        api_base=api_base,
        api_key_env=None,
        is_local=True,
        is_egress=False,
        supports_tools=True,
        supports_vision=supports_vision,
        context_window=context_window,
    )


def _anthropic(
    alias: str,
    model_id: str,
    *,
    context_window: int,
) -> ModelSpec:
    return ModelSpec(
        alias=alias,
        model=f"{_ANTHROPIC_PREFIX}{model_id}",
        api_base=None,
        api_key_env="ANTHROPIC_API_KEY",
        is_local=False,
        is_egress=True,
        supports_tools=True,
        supports_vision=True,
        context_window=context_window,
    )


def _openai(
    alias: str,
    model_id: str,
    *,
    context_window: int,
) -> ModelSpec:
    return ModelSpec(
        alias=alias,
        model=f"{_OPENAI_PREFIX}{model_id}",
        api_base=None,
        api_key_env="OPENAI_API_KEY",
        is_local=False,
        is_egress=True,
        supports_tools=True,
        supports_vision=True,
        context_window=context_window,
    )


# --- The registry --------------------------------------------------------------
# Default = local Qwen3-32B (Q4_K_M), non-egress. Cloud entries are opt-in and
# egress-flagged. Anthropic model IDs carry NO date suffix (design/llm.md).
MODEL_REGISTRY: dict[str, ModelSpec] = {
    # Local (default) --------------------------------------------------------
    DEFAULT_ALIAS: _local("local-qwen", "qwen3:32b", context_window=32_768),
    "local-qwen-fast": _local(
        "local-qwen-fast", "qwen3:30b-a3b-instruct-2507", context_window=32_768
    ),
    "local-embed": _local("local-embed", "nomic-embed-text", context_window=8_192),
    # Anthropic (opt-in, egress) --------------------------------------------
    "anthropic-haiku": _anthropic("anthropic-haiku", "claude-haiku-4-5", context_window=200_000),
    "anthropic-opus": _anthropic("anthropic-opus", "claude-opus-4-8", context_window=1_000_000),
    # OpenAI (opt-in, egress) -----------------------------------------------
    "openai-mini": _openai("openai-mini", "gpt-4.1-mini", context_window=1_000_000),
    "openai-gpt": _openai("openai-gpt", "gpt-4.1", context_window=1_000_000),
}


class UnknownModelError(KeyError):
    """Raised when an alias is not present in :data:`MODEL_REGISTRY`."""


def _ensure_prefix(model_id: str, prefix: str) -> str:
    """Prefix a bare provider model id for LiteLLM routing (idempotent)."""
    return model_id if "/" in model_id else f"{prefix}{model_id}"


def resolve_from_settings(spec: ModelSpec, settings: Settings) -> ModelSpec:
    """Overlay runtime :class:`Settings` onto a static :class:`ModelSpec` (PURE).

    * Every local (Ollama) entry gets ``api_base = settings.ollama_host``.
    * ``local-qwen`` (the default alias) resolves ``settings.llm_local_model``
      (bare ids like ``qwen3:14b`` are auto-prefixed with ``ollama_chat/``).
    * ``anthropic-haiku`` / ``anthropic-opus`` resolve ``settings.anthropic_model``
      / ``settings.anthropic_model_high``; ``openai-mini`` resolves
      ``settings.openai_model``.

    Capability + egress flags are never overridden — they are policy, not config.
    """
    if spec.is_local:
        if spec.alias == DEFAULT_ALIAS:
            spec = replace(spec, model=_ensure_prefix(settings.llm_local_model, _OLLAMA_PREFIX))
        return spec.with_api_base(settings.ollama_host)
    model_by_alias = {
        "anthropic-haiku": f"{_ANTHROPIC_PREFIX}{settings.anthropic_model}",
        "anthropic-opus": f"{_ANTHROPIC_PREFIX}{settings.anthropic_model_high}",
        "openai-mini": f"{_OPENAI_PREFIX}{settings.openai_model}",
    }
    model = model_by_alias.get(spec.alias)
    return replace(spec, model=model) if model else spec


def get_model(alias: str, *, settings: Settings | None = None) -> ModelSpec:
    """Resolve an alias to its :class:`ModelSpec`, with settings overlaid.

    Args:
        alias: A key of :data:`MODEL_REGISTRY`.
        settings: Explicit :class:`Settings` (tests); defaults to the cached
            process-wide instance.

    Returns:
        The matching :class:`ModelSpec` after :func:`resolve_from_settings`.

    Raises:
        UnknownModelError: If ``alias`` is not registered.
    """
    try:
        spec = MODEL_REGISTRY[alias]
    except KeyError as exc:
        known = ", ".join(sorted(MODEL_REGISTRY))
        raise UnknownModelError(f"unknown model alias {alias!r}; known: {known}") from exc
    if settings is None:
        from garmindash.config import get_settings  # lazy: keep module import-clean

        settings = get_settings()
    return resolve_from_settings(spec, settings)


def get_default_alias() -> str:
    """Return the default (local, non-egress) alias."""
    return DEFAULT_ALIAS


def list_aliases() -> list[str]:
    """Return all registered aliases (sorted, stable)."""
    return sorted(MODEL_REGISTRY)


def egress_aliases() -> list[str]:
    """Return aliases that would send data off-device (opt-in cloud models)."""
    return sorted(a for a, spec in MODEL_REGISTRY.items() if spec.is_egress)


__all__ = [
    "ModelSpec",
    "MODEL_REGISTRY",
    "DEFAULT_ALIAS",
    "DEFAULT_OLLAMA_API_BASE",
    "UnknownModelError",
    "get_model",
    "get_default_alias",
    "list_aliases",
    "egress_aliases",
    "resolve_from_settings",
]
