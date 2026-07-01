"""Unit tests for the PURE gateway logic: consent, redaction, audit, egress class.

No model is called and litellm is never imported here.
"""

from __future__ import annotations

import datetime as dt

import pytest

from garmindash.llm.gateway import (
    AuditRow,
    ConsentRow,
    EgressNotConsentedError,
    Provider,
    build_audit_row,
    check_consent,
    egress_host_of,
    hash_payload,
    is_egress_provider,
    provider_of,
    redact_for_egress,
    redact_messages,
    sha256_hex,
)
from garmindash.llm.registry import get_model

# --- Egress classification (off the enum, not the URL) -------------------------


def test_provider_enum_egress_flags() -> None:
    assert Provider.OLLAMA.is_egress is False
    assert Provider.ANTHROPIC.is_egress is True
    assert Provider.OPENAI.is_egress is True


def test_is_egress_provider_accepts_str_and_enum() -> None:
    assert is_egress_provider(Provider.ANTHROPIC) is True
    assert is_egress_provider("anthropic") is True
    assert is_egress_provider("ollama_chat") is False


def test_provider_of_from_spec() -> None:
    assert provider_of(get_model("local-qwen")) is Provider.OLLAMA
    assert provider_of(get_model("anthropic-haiku")) is Provider.ANTHROPIC
    assert provider_of(get_model("openai-mini")) is Provider.OPENAI


# --- Consent gate (fail-closed) ------------------------------------------------


def test_local_provider_never_requires_consent() -> None:
    check_consent(Provider.OLLAMA, None)  # must not raise


def test_egress_requires_consent_row() -> None:
    with pytest.raises(EgressNotConsentedError):
        check_consent(Provider.ANTHROPIC, None)


def test_egress_rejects_opted_out() -> None:
    row = ConsentRow(provider="anthropic", opted_in=False)
    with pytest.raises(EgressNotConsentedError):
        check_consent(Provider.ANTHROPIC, row)


def test_egress_rejects_none_opted_in() -> None:
    row = ConsentRow(provider="anthropic", opted_in=None)
    with pytest.raises(EgressNotConsentedError):
        check_consent(Provider.ANTHROPIC, row)


def test_egress_rejects_wrong_provider_row() -> None:
    row = ConsentRow(provider="openai", opted_in=True)
    with pytest.raises(EgressNotConsentedError):
        check_consent(Provider.ANTHROPIC, row)


def test_egress_allows_opted_in_matching_provider() -> None:
    row = ConsentRow(provider="anthropic", opted_in=True)
    check_consent(Provider.ANTHROPIC, row)  # must not raise


# --- PHI redaction -------------------------------------------------------------


def test_redact_email_phone_ssn_mrn() -> None:
    text = "Contact jane.doe@example.com or 555-123-4567, SSN 123-45-6789, MRN: A12345"
    res = redact_for_egress(text)
    assert "jane.doe@example.com" not in res.text
    assert "555-123-4567" not in res.text
    assert "123-45-6789" not in res.text
    assert "A12345" not in res.text
    # local-only map retains the originals
    assert "jane.doe@example.com" in res.redaction_map.values()


def test_redact_keeps_loinc_ucum_and_values() -> None:
    text = "resting HR 48 /min on 2026-06-30 (LOINC 40443-4)"
    res = redact_for_egress(text)
    assert "48" in res.text
    assert "/min" in res.text
    assert "40443-4" in res.text
    assert res.redaction_map == {}


def test_redact_messages_only_touches_string_content() -> None:
    msgs = [
        {"role": "system", "content": "cite only own records"},
        {"role": "user", "content": "email me at a@b.com"},
        {"role": "tool", "content": [{"type": "text", "text": "x"}]},  # non-str untouched
    ]
    out, merged = redact_messages(msgs)
    assert "a@b.com" not in out[1]["content"]
    assert "a@b.com" in merged.values()
    assert out[2]["content"] == msgs[2]["content"]


# --- Hashing -------------------------------------------------------------------


def test_sha256_hex_stable() -> None:
    assert sha256_hex("abc") == sha256_hex(b"abc")
    assert len(sha256_hex("abc")) == 64


def test_hash_payload_order_independent() -> None:
    a = hash_payload({"a": 1, "b": 2})
    b = hash_payload({"b": 2, "a": 1})
    assert a == b


# --- egress_host_of ------------------------------------------------------------


def test_egress_host_local_is_none() -> None:
    assert egress_host_of(get_model("local-qwen")) is None


def test_egress_host_cloud_defaults() -> None:
    assert egress_host_of(get_model("anthropic-haiku")) == "api.anthropic.com"
    assert egress_host_of(get_model("openai-mini")) == "api.openai.com"


# --- Audit row construction ----------------------------------------------------


def test_build_audit_row_from_usage() -> None:
    spec = get_model("anthropic-haiku")
    row = build_audit_row(
        spec=spec,
        request_hash="r" * 64,
        response_hash="s" * 64,
        usage={"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 8},
        latency_ms=1234,
        status="ok",
        prev_hash=None,
    )
    assert isinstance(row, AuditRow)
    assert row.provider == "anthropic"
    assert row.is_egress is True
    assert row.egress_host == "api.anthropic.com"
    assert row.input_tokens == 100
    assert row.output_tokens == 20
    assert row.cached_tokens == 8
    assert row.latency_ms == 1234
    assert row.status == "ok"
    assert len(row.row_hash) == 64
    assert isinstance(row.recorded, dt.datetime)
    assert row.recorded.tzinfo is not None  # UTC-aware


def test_build_audit_row_openai_usage_keys() -> None:
    spec = get_model("openai-mini")
    row = build_audit_row(
        spec=spec,
        request_hash="a",
        response_hash=None,
        usage={"prompt_tokens": 7, "completion_tokens": 3},
        latency_ms=10,
        status="ok",
    )
    assert row.input_tokens == 7
    assert row.output_tokens == 3


def test_build_audit_row_local_non_egress() -> None:
    spec = get_model("local-qwen")
    row = build_audit_row(
        spec=spec,
        request_hash="a",
        response_hash="b",
        usage={"prompt_tokens": 1, "completion_tokens": 1},
        latency_ms=5,
        status="ok",
    )
    assert row.is_egress is False
    assert row.egress_host is None


def test_audit_row_hash_chains() -> None:
    spec = get_model("local-qwen")
    fixed = dt.datetime(2026, 7, 2, tzinfo=dt.UTC)
    row1 = build_audit_row(
        spec=spec,
        request_hash="a",
        response_hash="b",
        usage={},
        latency_ms=1,
        status="ok",
        prev_hash=None,
        recorded=fixed,
    )
    row2 = build_audit_row(
        spec=spec,
        request_hash="a",
        response_hash="b",
        usage={},
        latency_ms=1,
        status="ok",
        prev_hash=row1.row_hash,
        recorded=fixed,
    )
    # Same fields but different prev_hash -> different row_hash (chain integrity).
    assert row2.prev_hash == row1.row_hash
    assert row2.row_hash != row1.row_hash


def test_audit_row_deterministic_for_same_inputs() -> None:
    spec = get_model("local-qwen")
    fixed = dt.datetime(2026, 7, 2, tzinfo=dt.UTC)
    kwargs = dict(
        spec=spec,
        request_hash="a",
        response_hash="b",
        usage={"prompt_tokens": 2},
        latency_ms=3,
        status="ok",
        prev_hash="p",
        recorded=fixed,
    )
    assert build_audit_row(**kwargs).row_hash == build_audit_row(**kwargs).row_hash


def test_audit_row_as_dict_iso_recorded() -> None:
    spec = get_model("local-qwen")
    row = build_audit_row(
        spec=spec,
        request_hash="a",
        response_hash="b",
        usage={},
        latency_ms=1,
        status="ok",
    )
    d = row.as_dict()
    assert isinstance(d["recorded"], str)
    assert d["row_hash"] == row.row_hash
