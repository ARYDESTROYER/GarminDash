"""Chat endpoints: SSE token stream + the model registry listing.

Mode-split on ``settings.use_mock_data``:

* **Mock (default)** — :func:`_stream_service` streams a deterministic canned
  reply token-by-token so the chat UI runs with zero infrastructure. Its SSE
  framing (``event: token`` / ``event: done`` with a ``token`` payload key) is
  pinned by tests and kept byte-identical.
* **Real** — :func:`garmindash.llm.chatstream.stream_chat`: deterministic
  safety screen first, then the LLM gateway with the requested alias (consent
  fail-closed for cloud aliases); an unreachable gateway/Ollama degrades to one
  graceful in-stream error frame, never a 500.

``GET /api/chat/models`` lists the model registry in BOTH modes — the registry
is static config resolved through :class:`~garmindash.config.Settings`, not
data. Response shape (frontend contract)::

    {"models": [{"alias", "provider", "model", "local", "requires_consent"}],
     "default": "<alias>"}
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from garmindash import mockdata
from garmindash.api.deps import Session, require_session
from garmindash.config import get_settings
from garmindash.llm.chatstream import stream_chat
from garmindash.llm.registry import get_default_alias, get_model, list_aliases

router = APIRouter(prefix="/api/chat", tags=["chat"])

# ModelSpec.provider is the LiteLLM prefix; the API exposes the plain name.
_PROVIDER_NAMES = {"ollama_chat": "ollama", "anthropic": "anthropic", "openai": "openai"}


class ChatMessage(BaseModel):
    """One turn in the conversation."""

    role: str
    content: str


class ChatRequest(BaseModel):
    """Body for ``POST /api/chat``."""

    messages: list[ChatMessage]
    model: str | None = None


def _sse(event: str, data: dict[str, object]) -> str:
    """Format one Server-Sent Event frame."""
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


async def _stream_service(req: ChatRequest) -> AsyncIterator[str]:
    """Yield SSE frames: a token stream then a terminal ``done`` event."""
    settings = get_settings()
    model = req.model or settings.llm_default_alias
    for token in mockdata.chat_tokens():
        yield _sse("token", {"token": token})
    yield _sse("done", {"model": model, "finish_reason": "stop"})


async def _stream_real(req: ChatRequest) -> AsyncIterator[str]:
    """Real mode: safety screen -> gateway stream (see ``llm/chatstream.py``)."""
    alias = req.model or get_settings().llm_default_alias
    history = [{"role": m.role, "content": m.content} for m in req.messages]
    async for frame in stream_chat(history, alias):
        yield frame


def _models_service() -> dict[str, object]:
    """Registry listing, identical in both modes (static config, not data)."""
    models = [
        {
            "alias": spec.alias,
            "provider": _PROVIDER_NAMES.get(spec.provider, spec.provider),
            "model": spec.model.partition("/")[2],
            "local": spec.is_local,
            "requires_consent": spec.is_egress,
        }
        for spec in (get_model(alias) for alias in list_aliases())
    ]
    configured = get_settings().llm_default_alias
    default = configured if configured in set(list_aliases()) else get_default_alias()
    return {"models": models, "default": default}


@router.post("")
async def chat(
    req: ChatRequest,
    _session: Annotated[Session, Depends(require_session)],
) -> StreamingResponse:
    """Stream a grounded assistant reply as SSE tokens."""
    stream = _stream_service(req) if get_settings().use_mock_data else _stream_real(req)
    return StreamingResponse(
        stream,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/models")
async def chat_models(
    _session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """`{ models: [{ alias, provider, model, local, requires_consent }], default }`."""
    return _models_service()
