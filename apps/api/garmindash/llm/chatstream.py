"""Real-mode chat SSE stream: safety screen -> gateway -> token frames.

This module backs ``POST /api/chat`` when ``use_mock_data`` is false (mock mode
keeps its canned stream in ``api/routers/chat.py``, untouched). It is split into
PURE frame builders (unit-tested byte-for-byte) and one thin async orchestrator.

SSE FRAMING CONTRACT (must match apps/web/components/chat/use-chat-stream.ts):
the frontend splits the byte stream on blank lines (``\\n\\n``), keeps only
``data:`` lines, JSON-decodes the payload, then

* ``{"type": "step", "step": {...}}`` -> merged into the tool-step timeline;
* any other JSON -> ``delta`` (falling back to ``text``) is appended to the
  assistant message content;
* ``[DONE]`` payloads are ignored.

So every frame here is ``event: <name>\\ndata: <json>\\n\\n`` with the JSON
carrying ``type`` plus ``delta``/``text``. Frames emitted:

* ``event: token``  -> ``{"type": "token", "delta": "<chunk>"}``
* ``event: safety`` -> ``{"type": "safety", "kind", "title", "text"}``
* ``event: error``  -> ``{"type": "error", "text": "<graceful message>"}``
* ``event: done``   -> ``{"type": "done", "model", "finish_reason"}``

INVARIANTS:

* The deterministic safety screen (:func:`garmindash.llm.safety.screen_input`)
  runs BEFORE any model call; a crisis/emergency hit streams the fixed card and
  never touches the gateway.
* Consent is fail-closed: cloud aliases without a stored opt-in surface as a
  single graceful ``error`` frame (the gateway raises
  :class:`~garmindash.llm.gateway.EgressNotConsentedError` before building any
  client) — never a 500.
* Gateway/Ollama unreachability (litellm missing, connection refused, ...) also
  degrades to one graceful ``error`` frame; the HTTP response stays 200.
* The gateway call seam is injectable (``gateway_call``) so unit tests stream
  fake chunks with no litellm import and no network.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

from garmindash.llm import gateway as _gateway
from garmindash.llm.registry import UnknownModelError, get_model
from garmindash.llm.safety import SYSTEM_PROMPT, CrisisCard, screen_input

# --- PURE frame builders ---------------------------------------------------------


def sse_frame(event: str, data: dict[str, Any]) -> str:
    """Format one Server-Sent Event frame (``event:`` + JSON ``data:``)."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def token_frame(delta: str) -> str:
    """A content chunk the frontend appends to the assistant message."""
    return sse_frame("token", {"type": "token", "delta": delta})


def safety_frame(card: CrisisCard) -> str:
    """The fixed crisis/emergency card, rendered as message content."""
    return sse_frame(
        "safety",
        {"type": "safety", "kind": card.kind, "title": card.title, "text": card.message},
    )


def error_frame(text: str) -> str:
    """A single graceful error rendered as message content (never a 500)."""
    return sse_frame("error", {"type": "error", "text": text})


def done_frame(model: str, finish_reason: str = "stop") -> str:
    """Terminal frame (content-free for the frontend; useful for tests/tools)."""
    return sse_frame("done", {"type": "done", "model": model, "finish_reason": finish_reason})


def delta_text_of(chunk: Any) -> str | None:
    """Extract the delta content string from one streamed chunk (SDK or dict)."""
    choices = getattr(chunk, "choices", None)
    if choices is None and isinstance(chunk, dict):
        choices = chunk.get("choices")
    if not choices:
        return None
    first = choices[0]
    delta = getattr(first, "delta", None)
    if delta is None and isinstance(first, dict):
        delta = first.get("delta")
    if delta is None:
        return None
    content = getattr(delta, "content", None)
    if content is None and isinstance(delta, dict):
        content = delta.get("content")
    return content if isinstance(content, str) else None


def last_user_content(messages: list[dict[str, Any]]) -> str | None:
    """The most recent user turn's content (the text the safety screen sees)."""
    for msg in reversed(messages):
        if msg.get("role") == "user" and isinstance(msg.get("content"), str):
            return msg["content"]
    return None


# --- Graceful error copy (fixed, unit-pinned) -------------------------------------

CONSENT_ERROR_TEXT = (
    "This model sends data off-device and cloud egress is not enabled for it. "
    "Enable provider consent in Settings, or switch to the local model."
)
UNREACHABLE_ERROR_TEXT = (
    "The model backend is unreachable right now (is Ollama running?). "
    "Your message was not processed — please try again."
)


def unknown_model_error_text(alias: str) -> str:
    """Copy for an unregistered alias (no internals leaked)."""
    return f"Unknown model alias {alias!r}. Pick a model from /api/chat/models."


# --- Orchestrator ------------------------------------------------------------------


async def stream_chat(
    messages: list[dict[str, Any]],
    alias: str,
    *,
    gateway_call: Any | None = None,
    consent_reader: Any | None = None,
    audit_writer: Any | None = None,
) -> AsyncIterator[str]:
    """Yield SSE frames for one real-mode chat turn.

    Order: deterministic safety screen -> alias resolution -> gateway streaming
    call (system prompt prepended) -> ``done``. Every failure mode collapses to
    one graceful ``error`` frame plus a terminal ``done`` — the stream never
    raises once it has started.

    Args:
        messages: ``[{role, content}, ...]`` history from the frontend.
        alias: Registry alias to answer with (consent fail-closed for cloud).
        gateway_call: Injection seam for tests; defaults to
            :func:`garmindash.llm.gateway.call_llm` (resolved at call time so
            monkeypatching the gateway works).
        consent_reader / audit_writer: Passed through to the gateway.
    """
    card = screen_input(last_user_content(messages))
    if card is not None:
        yield safety_frame(card)
        yield done_frame(alias, finish_reason="safety")
        return

    try:
        get_model(alias)  # validate BEFORE opening the model path
    except UnknownModelError:
        yield error_frame(unknown_model_error_text(alias))
        yield done_frame(alias, finish_reason="error")
        return

    call = gateway_call if gateway_call is not None else _gateway.call_llm
    request = _gateway.LLMRequest(
        messages=[{"role": "system", "content": SYSTEM_PROMPT}, *messages],
        stream=True,
        temperature=0.2,
    )
    try:
        response = await call(
            alias,
            request,
            consent_reader=consent_reader,
            audit_writer=audit_writer,
        )
        if hasattr(response, "__aiter__"):
            async for chunk in response:
                delta = delta_text_of(chunk)
                if delta:
                    yield token_frame(delta)
        else:  # non-streaming fallback: emit the whole message as one chunk
            content = _gateway.response_content(response)
            if content:
                yield token_frame(content)
    except _gateway.EgressNotConsentedError:
        yield error_frame(CONSENT_ERROR_TEXT)
        yield done_frame(alias, finish_reason="error")
        return
    except Exception:  # noqa: BLE001 - unreachable backend is an expected state
        yield error_frame(UNREACHABLE_ERROR_TEXT)
        yield done_frame(alias, finish_reason="error")
        return
    yield done_frame(alias, finish_reason="stop")


__all__ = [
    "CONSENT_ERROR_TEXT",
    "UNREACHABLE_ERROR_TEXT",
    "delta_text_of",
    "done_frame",
    "error_frame",
    "last_user_content",
    "safety_frame",
    "sse_frame",
    "stream_chat",
    "token_frame",
    "unknown_model_error_text",
]
