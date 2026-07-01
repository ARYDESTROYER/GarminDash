"""Chat endpoint: SSE token stream from a canned, grounded reply.

Real impl routes through the LLM gateway (local-default, cloud-opt-in). Here we
stream a deterministic canned reply token-by-token so the chat UI is runnable.
The service seam is :func:`_stream_service`.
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

router = APIRouter(prefix="/api/chat", tags=["chat"])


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


@router.post("")
async def chat(
    req: ChatRequest,
    _session: Annotated[Session, Depends(require_session)],
) -> StreamingResponse:
    """Stream a grounded assistant reply as SSE tokens."""
    return StreamingResponse(
        _stream_service(req),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
