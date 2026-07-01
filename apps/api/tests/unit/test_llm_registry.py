"""Unit tests for the LLM model registry (PURE, no heavy imports)."""

from __future__ import annotations

import pytest

from garmindash.llm.registry import (
    DEFAULT_ALIAS,
    DEFAULT_OLLAMA_API_BASE,
    MODEL_REGISTRY,
    ModelSpec,
    UnknownModelError,
    egress_aliases,
    get_default_alias,
    get_model,
    list_aliases,
)


def test_default_alias_is_local_and_non_egress() -> None:
    spec = get_model(DEFAULT_ALIAS)
    assert spec.is_local is True
    assert spec.is_egress is False
    assert spec.model.startswith("ollama_chat/")
    assert spec.api_key_env is None
    assert spec.api_base == DEFAULT_OLLAMA_API_BASE


def test_default_alias_resolves_qwen() -> None:
    assert get_default_alias() == DEFAULT_ALIAS
    assert get_model(DEFAULT_ALIAS).model == "ollama_chat/qwen3:32b"


def test_anthropic_entries_are_egress_and_no_date_suffix() -> None:
    for alias in ("anthropic-haiku", "anthropic-opus"):
        spec = get_model(alias)
        assert spec.is_egress is True
        assert spec.is_local is False
        assert spec.model.startswith("anthropic/")
        assert spec.api_key_env == "ANTHROPIC_API_KEY"
        # No date suffix (aliases 404 with dates).
        assert not spec.model.rstrip().endswith(tuple("0123456789")) or "-20" not in spec.model


def test_anthropic_model_ids_exact() -> None:
    assert get_model("anthropic-haiku").model == "anthropic/claude-haiku-4-5"
    assert get_model("anthropic-opus").model == "anthropic/claude-opus-4-8"


def test_openai_entries_are_egress_optin() -> None:
    spec = get_model("openai-mini")
    assert spec.is_egress is True
    assert spec.is_local is False
    assert spec.model.startswith("openai/")
    assert spec.api_key_env == "OPENAI_API_KEY"


def test_every_local_entry_is_non_egress() -> None:
    for spec in MODEL_REGISTRY.values():
        if spec.is_local:
            assert spec.is_egress is False
            assert spec.api_key_env is None


def test_every_cloud_entry_is_egress() -> None:
    for spec in MODEL_REGISTRY.values():
        if not spec.is_local:
            assert spec.is_egress is True
            assert spec.api_key_env is not None


def test_egress_aliases_lists_only_cloud() -> None:
    egress = set(egress_aliases())
    assert "anthropic-haiku" in egress
    assert "openai-mini" in egress
    assert DEFAULT_ALIAS not in egress


def test_get_model_unknown_raises() -> None:
    with pytest.raises(UnknownModelError):
        get_model("does-not-exist")


def test_provider_property() -> None:
    assert get_model(DEFAULT_ALIAS).provider == "ollama_chat"
    assert get_model("anthropic-haiku").provider == "anthropic"
    assert get_model("openai-mini").provider == "openai"


def test_modelspec_is_frozen() -> None:
    spec = get_model(DEFAULT_ALIAS)
    with pytest.raises((AttributeError, TypeError)):
        spec.alias = "mutated"  # type: ignore[misc]


def test_with_api_base_override() -> None:
    spec = get_model(DEFAULT_ALIAS)
    other = spec.with_api_base("http://ollama:11434")
    assert other.api_base == "http://ollama:11434"
    assert spec.api_base == DEFAULT_OLLAMA_API_BASE  # original unchanged
    assert isinstance(other, ModelSpec)


def test_list_aliases_sorted_and_complete() -> None:
    aliases = list_aliases()
    assert aliases == sorted(MODEL_REGISTRY)
    assert DEFAULT_ALIAS in aliases


def test_context_windows_positive() -> None:
    for spec in MODEL_REGISTRY.values():
        assert spec.context_window > 0
