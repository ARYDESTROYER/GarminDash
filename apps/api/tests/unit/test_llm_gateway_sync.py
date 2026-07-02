"""Regression tests: the sync gateway convenience + the Layer-1 parse call.

``extract_verbatim`` used to call ``call_llm(model=..., system=..., ...)`` — a
guaranteed TypeError against the real async
``call_llm(provider_alias, request, *, ...)`` signature. These tests stub the
gateway at the ``call_llm`` seam with the EXACT real signature and drive the
full sync path (``extract_verbatim`` -> ``complete_structured`` ->
``run_coroutine_sync`` -> ``call_llm``) so any future drift fails loudly.
litellm is never imported.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from garmindash.ingest.labs.parse import extract_verbatim
from garmindash.ingest.labs.schema import strict_json_schema
from garmindash.llm import gateway
from garmindash.llm.gateway import LLMRequest, complete_structured, run_coroutine_sync

_REPORT_JSON = json.dumps(
    {
        "lab_name": "LabCorp",
        "analytes": [
            {"analyte_name": "Glucose", "value": 95.0, "unit": "mg/dL"},
            {"analyte_name": "HbA1c", "value": 5.4, "unit": "%"},
        ],
    }
)


def _fake_call_llm(content: str | None, captured: dict[str, Any]):
    """An async stub with the EXACT signature of the real ``call_llm``."""

    async def fake(
        provider_alias: str,
        request: LLMRequest,
        *,
        consent_reader: Any | None = None,
        audit_writer: Any | None = None,
        prev_hash: str | None = None,
    ) -> Any:
        captured["provider_alias"] = provider_alias
        captured["request"] = request
        captured["consent_reader"] = consent_reader
        return {"choices": [{"message": {"content": content}}]}

    return fake


# --- complete_structured --------------------------------------------------------


def test_complete_structured_builds_request_and_returns_content(monkeypatch) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr(gateway, "call_llm", _fake_call_llm('{"ok": true}', captured))

    raw = complete_structured(
        model="local-qwen",
        system="sys prompt",
        user="user text",
        response_schema={"type": "object", "properties": {}},
    )

    assert raw == '{"ok": true}'
    assert captured["provider_alias"] == "local-qwen"
    request = captured["request"]
    assert isinstance(request, LLMRequest)
    assert request.stream is False
    assert request.messages == [
        {"role": "system", "content": "sys prompt"},
        {"role": "user", "content": "user text"},
    ]
    rf = request.extra["response_format"]
    assert rf["type"] == "json_schema"
    assert rf["json_schema"]["strict"] is True
    assert rf["json_schema"]["schema"] == {"type": "object", "properties": {}}


def test_complete_structured_without_schema_has_no_response_format(monkeypatch) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr(gateway, "call_llm", _fake_call_llm("plain", captured))
    assert complete_structured(model="local-qwen", system="s", user="u") == "plain"
    assert "response_format" not in captured["request"].extra


def test_complete_structured_empty_content_raises(monkeypatch) -> None:
    monkeypatch.setattr(gateway, "call_llm", _fake_call_llm(None, {}))
    with pytest.raises(RuntimeError, match="no content"):
        complete_structured(model="local-qwen", system="s", user="u")


def test_complete_structured_works_inside_running_event_loop(monkeypatch) -> None:
    """Sync helper invoked from async context must not deadlock/re-enter the loop."""
    monkeypatch.setattr(gateway, "call_llm", _fake_call_llm("looped", {}))

    async def scenario() -> str:
        return complete_structured(model="local-qwen", system="s", user="u")

    assert asyncio.run(scenario()) == "looped"


def test_run_coroutine_sync_no_loop() -> None:
    async def coro() -> int:
        return 41 + 1

    assert run_coroutine_sync(coro()) == 42


# --- extract_verbatim (the crashing call, end-to-end through the sync gateway) ---


def test_extract_verbatim_via_stubbed_sync_gateway(monkeypatch) -> None:
    captured: dict[str, Any] = {}
    monkeypatch.setattr(gateway, "call_llm", _fake_call_llm(_REPORT_JSON, captured))

    report = extract_verbatim("GLUCOSE 95 mg/dL", model="local-qwen")

    assert captured["provider_alias"] == "local-qwen"  # alias, not raw model id
    assert [a.analyte_name for a in report.analytes] == ["Glucose", "HbA1c"]
    assert report.analytes[0].unit == "mg/dL"  # verbatim, not canonicalized
    # The strict LabReport schema is applied as the response constraint.
    request = captured["request"]
    schema = request.extra["response_format"]["json_schema"]["schema"]
    assert schema == strict_json_schema()
    # The verbatim system prompt is the system message; the text is the user turn.
    assert request.messages[0]["role"] == "system"
    assert request.messages[1] == {"role": "user", "content": "GLUCOSE 95 mg/dL"}


def test_extract_verbatim_keeps_llm_call_injection_seam() -> None:
    seen: dict[str, Any] = {}

    def stub(*, system: str, user: str, schema: dict[str, Any]) -> str:
        seen["system"], seen["user"], seen["schema"] = system, user, schema
        return _REPORT_JSON

    report = extract_verbatim("some text", model="local-qwen", llm_call=stub)
    assert len(report.analytes) == 2
    assert seen["user"] == "some text"
    assert seen["schema"] == strict_json_schema()
    assert "VERBATIM" in seen["system"]


def test_extract_verbatim_invalid_json_raises() -> None:
    def stub(**_: Any) -> str:
        return "not json at all"

    with pytest.raises(Exception):  # noqa: B017 - pydantic ValidationError family
        extract_verbatim("text", model="local-qwen", llm_call=stub)


# --- uploads._try_llm_parse must stay sync + any-Exception-safe -------------------


def test_try_llm_parse_returns_none_when_gateway_raises(monkeypatch) -> None:
    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("ollama unreachable")

    monkeypatch.setattr(gateway, "call_llm", boom)
    from garmindash.api.uploads import _try_llm_parse

    assert _try_llm_parse("GLUCOSE 95 mg/dL") is None


def test_try_llm_parse_returns_report_on_success(monkeypatch) -> None:
    monkeypatch.setattr(gateway, "call_llm", _fake_call_llm(_REPORT_JSON, {}))
    from garmindash.api.uploads import _try_llm_parse

    report = _try_llm_parse("GLUCOSE 95 mg/dL")
    assert report is not None
    assert report.lab_name == "LabCorp"
