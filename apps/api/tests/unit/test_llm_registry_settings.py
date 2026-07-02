"""Registry <- Settings resolution: env config must actually flow through.

The static :data:`MODEL_REGISTRY` holds defaults only; :func:`get_model`
overlays ``ollama_host`` / ``llm_local_model`` / ``anthropic_model`` /
``anthropic_model_high`` / ``openai_model``. Capability + egress flags are
policy and must NEVER be settings-driven.
"""

from __future__ import annotations

import pytest

from garmindash.config import Settings, get_settings
from garmindash.llm.registry import (
    DEFAULT_ALIAS,
    DEFAULT_OLLAMA_API_BASE,
    MODEL_REGISTRY,
    get_model,
    resolve_from_settings,
)


def _settings(**overrides: object) -> Settings:
    """Hermetic Settings: no .env file, explicit overrides only."""
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


# --- explicit Settings object ---------------------------------------------------


def test_ollama_host_flows_to_every_local_entry() -> None:
    s = _settings(ollama_host="http://ollama-box:11434")
    for alias, static in MODEL_REGISTRY.items():
        spec = get_model(alias, settings=s)
        if static.is_local:
            assert spec.api_base == "http://ollama-box:11434"
        else:
            assert spec.api_base is None  # cloud entries use the SDK default


def test_llm_local_model_overrides_default_alias() -> None:
    s = _settings(llm_local_model="ollama_chat/qwen3:14b")
    assert get_model(DEFAULT_ALIAS, settings=s).model == "ollama_chat/qwen3:14b"
    # Non-default local aliases keep their pinned ids.
    assert get_model("local-embed", settings=s).model == "ollama_chat/nomic-embed-text"


def test_bare_local_model_id_gets_ollama_chat_prefix() -> None:
    s = _settings(llm_local_model="qwen3:14b")
    assert get_model(DEFAULT_ALIAS, settings=s).model == "ollama_chat/qwen3:14b"


def test_cloud_model_ids_flow_from_settings() -> None:
    s = _settings(
        anthropic_model="claude-haiku-9",
        anthropic_model_high="claude-opus-9",
        openai_model="gpt-9-mini",
    )
    assert get_model("anthropic-haiku", settings=s).model == "anthropic/claude-haiku-9"
    assert get_model("anthropic-opus", settings=s).model == "anthropic/claude-opus-9"
    assert get_model("openai-mini", settings=s).model == "openai/gpt-9-mini"
    # openai-gpt has no settings knob; stays pinned.
    assert get_model("openai-gpt", settings=s).model == "openai/gpt-4.1"


def test_flags_are_policy_and_never_settings_driven() -> None:
    s = _settings(ollama_host="http://elsewhere:1", anthropic_model="whatever")
    local = get_model(DEFAULT_ALIAS, settings=s)
    cloud = get_model("anthropic-haiku", settings=s)
    assert (local.is_local, local.is_egress, local.api_key_env) == (True, False, None)
    assert (cloud.is_local, cloud.is_egress) == (False, True)
    assert cloud.api_key_env == "ANTHROPIC_API_KEY"


def test_default_settings_reproduce_static_registry_values() -> None:
    s = _settings()
    spec = get_model(DEFAULT_ALIAS, settings=s)
    assert spec.model == "ollama_chat/qwen3:32b"
    assert spec.api_base == DEFAULT_OLLAMA_API_BASE
    assert get_model("anthropic-haiku", settings=s).model == "anthropic/claude-haiku-4-5"


def test_resolve_from_settings_does_not_mutate_registry() -> None:
    before = MODEL_REGISTRY[DEFAULT_ALIAS]
    resolve_from_settings(before, _settings(ollama_host="http://x:1", llm_local_model="y"))
    assert MODEL_REGISTRY[DEFAULT_ALIAS] is before
    assert before.api_base == DEFAULT_OLLAMA_API_BASE


# --- env flow-through (the cached process settings) ------------------------------


@pytest.fixture()
def fresh_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_env_overrides_flow_through_get_model(monkeypatch, fresh_settings_cache) -> None:
    monkeypatch.setenv("OLLAMA_HOST", "http://envhost:11434")
    monkeypatch.setenv("LLM_LOCAL_MODEL", "ollama_chat/env-model")
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-env")
    get_settings.cache_clear()

    spec = get_model(DEFAULT_ALIAS)
    assert spec.api_base == "http://envhost:11434"
    assert spec.model == "ollama_chat/env-model"
    assert get_model("anthropic-haiku").model == "anthropic/claude-env"
