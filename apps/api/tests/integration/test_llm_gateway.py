"""Integration coverage for the LLM gateway orchestration + pglast SQL guard.

Marked ``@pytest.mark.integration``. These exercise the choke-point wiring
(consent re-read -> redaction -> audit write) with a stubbed ``litellm`` module,
and the authoritative ``pglast`` AST parse path. They require the ``litellm`` /
``pglast`` extras and are skipped when those are unavailable, so the pure-unit
suite never imports them.

No network and no DB are used: ``litellm.acompletion`` is monkeypatched and the
consent/audit sinks are in-memory async callables.
"""

from __future__ import annotations

import sys
import types

import pytest

from garmindash.llm.gateway import (
    AuditRow,
    ConsentRow,
    EgressNotConsentedError,
    LLMRequest,
    call_llm,
)

pytestmark = pytest.mark.integration


class _FakeUsage:
    def __init__(self) -> None:
        self.prompt_tokens = 11
        self.completion_tokens = 5

    def model_dump(self) -> dict[str, int]:
        return {"prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens}


class _FakeResponse:
    def __init__(self, seen: dict) -> None:
        self.usage = _FakeUsage()
        self._seen = seen

    def model_dump(self) -> dict:
        return {"choices": [{"message": {"content": "ok"}}], "seen": self._seen}


@pytest.fixture()
def fake_litellm(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Install a stub ``litellm`` module capturing the acompletion kwargs."""
    captured: dict = {}
    mod = types.ModuleType("litellm")
    mod.drop_params = False  # type: ignore[attr-defined]

    async def _acompletion(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return _FakeResponse(kwargs)

    mod.acompletion = _acompletion  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "litellm", mod)
    return captured


@pytest.mark.asyncio
async def test_local_call_writes_audit_no_consent_needed(fake_litellm: dict) -> None:
    rows: list[AuditRow] = []

    async def audit_writer(row: AuditRow) -> None:
        rows.append(row)

    await call_llm(
        "local-qwen",
        LLMRequest(messages=[{"role": "user", "content": "hi"}]),
        audit_writer=audit_writer,
    )
    assert fake_litellm["model"] == "ollama_chat/qwen3:32b"
    assert len(rows) == 1
    assert rows[0].is_egress is False
    assert rows[0].input_tokens == 11
    assert rows[0].output_tokens == 5
    assert rows[0].status == "ok"


@pytest.mark.asyncio
async def test_egress_call_rereads_consent_and_redacts(fake_litellm: dict) -> None:
    reads: list[str] = []
    rows: list[AuditRow] = []

    async def consent_reader(provider: str) -> ConsentRow:
        reads.append(provider)
        return ConsentRow(provider=provider, opted_in=True)

    async def audit_writer(row: AuditRow) -> None:
        rows.append(row)

    await call_llm(
        "anthropic-haiku",
        LLMRequest(messages=[{"role": "user", "content": "email me at a@b.com"}]),
        consent_reader=consent_reader,
        audit_writer=audit_writer,
    )
    # Consent was re-read for the exact provider.
    assert reads == ["anthropic"]
    # PHI was redacted before it reached the (fake) client.
    sent = fake_litellm["messages"][0]["content"]
    assert "a@b.com" not in sent
    assert rows[0].is_egress is True
    assert rows[0].egress_host == "api.anthropic.com"


@pytest.mark.asyncio
async def test_egress_without_consent_fails_closed_and_never_calls(fake_litellm: dict) -> None:
    async def consent_reader(provider: str) -> ConsentRow:
        return ConsentRow(provider=provider, opted_in=False)

    with pytest.raises(EgressNotConsentedError):
        await call_llm(
            "anthropic-haiku",
            LLMRequest(messages=[{"role": "user", "content": "hi"}]),
            consent_reader=consent_reader,
        )
    # The client was never constructed/called (fail-closed BEFORE egress).
    assert fake_litellm == {}


def test_pglast_parse_accepts_select_and_rejects_dml() -> None:
    pglast = pytest.importorskip("pglast")
    assert pglast is not None
    from garmindash.llm.tools import SqlGuardError, parse_readonly_sql

    out = parse_readonly_sql("SELECT value_num FROM observation")
    assert "LIMIT" in out.upper()

    with pytest.raises(SqlGuardError):
        parse_readonly_sql("DELETE FROM observation")
    with pytest.raises(SqlGuardError):
        parse_readonly_sql("SELECT 1; SELECT 2")
