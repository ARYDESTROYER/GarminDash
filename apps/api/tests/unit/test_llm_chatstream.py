"""Unit tests for the real-mode chat SSE stream (frames pinned byte-for-byte).

The framing must stay parseable by apps/web/components/chat/use-chat-stream.ts:
frames split on blank lines, ``data:`` JSON with ``type`` + ``delta``/``text``.
The gateway is stubbed through the ``gateway_call`` seam — litellm is never
imported and nothing hits the network.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from garmindash.llm.chatstream import (
    CONSENT_ERROR_TEXT,
    UNREACHABLE_ERROR_TEXT,
    delta_text_of,
    done_frame,
    error_frame,
    last_user_content,
    safety_frame,
    stream_chat,
    token_frame,
    unknown_model_error_text,
)
from garmindash.llm.gateway import EgressNotConsentedError
from garmindash.llm.safety import screen_input


def _collect(agen: AsyncIterator[str]) -> list[str]:
    async def run() -> list[str]:
        return [frame async for frame in agen]

    return asyncio.run(run())


def _parse(frame: str) -> tuple[str, dict[str, Any]]:
    """(event, decoded data) for one frame — mirrors the frontend's parser."""
    assert frame.endswith("\n\n")
    lines = frame[:-2].split("\n")
    event = next(line[6:].strip() for line in lines if line.startswith("event:"))
    data = "\n".join(line[5:].strip() for line in lines if line.startswith("data:"))
    return event, json.loads(data)


# --- PURE frame builders (exact bytes) -------------------------------------------


def test_token_frame_exact_bytes() -> None:
    assert token_frame("Hi") == 'event: token\ndata: {"type": "token", "delta": "Hi"}\n\n'


def test_done_frame_exact_bytes() -> None:
    assert done_frame("local-qwen") == (
        'event: done\ndata: {"type": "done", "model": "local-qwen", "finish_reason": "stop"}\n\n'
    )


def test_error_frame_exact_bytes() -> None:
    assert error_frame("nope") == 'event: error\ndata: {"type": "error", "text": "nope"}\n\n'


def test_safety_frame_carries_card_text() -> None:
    card = screen_input("I want to kill myself")
    assert card is not None
    event, data = _parse(safety_frame(card))
    assert event == "safety"
    assert data["type"] == "safety"
    assert data["kind"] == "crisis"
    assert "988" in data["text"]


def test_delta_text_of_dict_and_missing() -> None:
    assert delta_text_of({"choices": [{"delta": {"content": "x"}}]}) == "x"
    assert delta_text_of({"choices": [{"delta": {"content": None}}]}) is None
    assert delta_text_of({"choices": []}) is None
    assert delta_text_of({}) is None


def test_last_user_content_picks_most_recent_user_turn() -> None:
    msgs = [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": "second"},
    ]
    assert last_user_content(msgs) == "second"
    assert last_user_content([{"role": "assistant", "content": "x"}]) is None


# --- stream_chat orchestration ----------------------------------------------------


def _fake_gateway(chunks: list[str], captured: dict[str, Any]):
    async def call(alias: str, request: Any, *, consent_reader=None, audit_writer=None) -> Any:
        captured["alias"] = alias
        captured["request"] = request

        async def gen() -> AsyncIterator[dict[str, Any]]:
            for c in chunks:
                yield {"choices": [{"delta": {"content": c}}]}

        return gen()

    return call


def test_stream_chat_happy_path_tokens_then_done() -> None:
    captured: dict[str, Any] = {}
    frames = _collect(
        stream_chat(
            [{"role": "user", "content": "how did I sleep?"}],
            "local-qwen",
            gateway_call=_fake_gateway(["Sleep", " was", " fine."], captured),
        )
    )
    parsed = [_parse(f) for f in frames]
    assert [e for e, _ in parsed] == ["token", "token", "token", "done"]
    assert "".join(d["delta"] for e, d in parsed if e == "token") == "Sleep was fine."
    assert parsed[-1][1] == {"type": "done", "model": "local-qwen", "finish_reason": "stop"}
    # The versioned system prompt is prepended; stream mode requested.
    request = captured["request"]
    assert request.messages[0]["role"] == "system"
    assert "SYSTEM PROMPT v" in request.messages[0]["content"]
    assert request.messages[-1] == {"role": "user", "content": "how did I sleep?"}
    assert request.stream is True


def test_stream_chat_safety_short_circuits_before_gateway() -> None:
    captured: dict[str, Any] = {}
    frames = _collect(
        stream_chat(
            [{"role": "user", "content": "I want to kill myself"}],
            "local-qwen",
            gateway_call=_fake_gateway(["never"], captured),
        )
    )
    assert captured == {}  # the model is NEVER called
    events = [_parse(f)[0] for f in frames]
    assert events == ["safety", "done"]
    assert _parse(frames[-1])[1]["finish_reason"] == "safety"


def test_stream_chat_consent_fail_closed_is_graceful() -> None:
    async def call(alias: str, request: Any, *, consent_reader=None, audit_writer=None) -> Any:
        raise EgressNotConsentedError("no opt-in")

    frames = _collect(
        stream_chat([{"role": "user", "content": "hi"}], "anthropic-haiku", gateway_call=call)
    )
    parsed = [_parse(f) for f in frames]
    assert [e for e, _ in parsed] == ["error", "done"]
    assert parsed[0][1]["text"] == CONSENT_ERROR_TEXT
    assert parsed[1][1]["finish_reason"] == "error"


def test_stream_chat_unreachable_gateway_is_graceful() -> None:
    async def call(alias: str, request: Any, *, consent_reader=None, audit_writer=None) -> Any:
        raise ConnectionError("connection refused")

    frames = _collect(
        stream_chat([{"role": "user", "content": "hi"}], "local-qwen", gateway_call=call)
    )
    parsed = [_parse(f) for f in frames]
    assert [e for e, _ in parsed] == ["error", "done"]
    assert parsed[0][1]["text"] == UNREACHABLE_ERROR_TEXT


def test_stream_chat_unknown_alias_is_graceful() -> None:
    frames = _collect(
        stream_chat(
            [{"role": "user", "content": "hi"}],
            "no-such-model",
            gateway_call=_fake_gateway(["x"], {}),
        )
    )
    parsed = [_parse(f) for f in frames]
    assert [e for e, _ in parsed] == ["error", "done"]
    assert parsed[0][1]["text"] == unknown_model_error_text("no-such-model")


def test_stream_chat_non_streaming_response_emits_single_token() -> None:
    async def call(alias: str, request: Any, *, consent_reader=None, audit_writer=None) -> Any:
        return {"choices": [{"message": {"content": "whole reply"}}]}

    frames = _collect(
        stream_chat([{"role": "user", "content": "hi"}], "local-qwen", gateway_call=call)
    )
    parsed = [_parse(f) for f in frames]
    assert [e for e, _ in parsed] == ["token", "done"]
    assert parsed[0][1]["delta"] == "whole reply"


def test_stream_chat_default_seam_uses_gateway_call_llm(monkeypatch) -> None:
    """With no injected call, the module resolves gateway.call_llm at call time."""
    from garmindash.llm import gateway

    async def fake(
        alias: str, request: Any, *, consent_reader=None, audit_writer=None, prev_hash=None
    ) -> Any:  # noqa: E501
        async def gen() -> AsyncIterator[dict[str, Any]]:
            yield {"choices": [{"delta": {"content": "patched"}}]}

        return gen()

    monkeypatch.setattr(gateway, "call_llm", fake)
    frames = _collect(stream_chat([{"role": "user", "content": "hi"}], "local-qwen"))
    assert _parse(frames[0]) == ("token", {"type": "token", "delta": "patched"})
