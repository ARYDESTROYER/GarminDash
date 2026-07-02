"""Chat router: models listing (exact shape, both modes) + mode-split streaming.

Mock mode's canned SSE stream is pinned byte-for-byte here — it must never
change shape (the smoke test and this file both guard it). Real mode is driven
through a stubbed gateway so no litellm import and no network happen.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from garmindash import mockdata
from garmindash.app import create_app
from garmindash.config import get_settings
from garmindash.llm.chatstream import CONSENT_ERROR_TEXT, UNREACHABLE_ERROR_TEXT
from garmindash.llm.registry import MODEL_REGISTRY


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture()
def real_client(monkeypatch) -> Iterator[TestClient]:
    """A client with USE_MOCK_DATA=false (real chat path); settings cache restored."""
    monkeypatch.setenv("USE_MOCK_DATA", "false")
    get_settings.cache_clear()
    yield TestClient(create_app())
    get_settings.cache_clear()


def _frames(body: str) -> list[tuple[str, dict[str, Any]]]:
    """Parse an SSE body the way the frontend does (split on blank lines)."""
    out: list[tuple[str, dict[str, Any]]] = []
    for raw in body.split("\n\n"):
        if not raw.strip():
            continue
        lines = raw.split("\n")
        event = next(line[6:].strip() for line in lines if line.startswith("event:"))
        data = "\n".join(line[5:].strip() for line in lines if line.startswith("data:"))
        out.append((event, json.loads(data)))
    return out


# --- GET /api/chat/models (exact contract, both modes) ----------------------------

_MODEL_KEYS = {"alias", "provider", "model", "local", "requires_consent"}


def _assert_models_shape(body: dict[str, Any]) -> None:
    assert set(body.keys()) == {"models", "default"}
    assert body["default"] == "local-qwen"
    assert len(body["models"]) == len(MODEL_REGISTRY)
    for entry in body["models"]:
        assert set(entry.keys()) == _MODEL_KEYS
        assert entry["provider"] in {"ollama", "anthropic", "openai"}
        assert isinstance(entry["local"], bool)
        assert isinstance(entry["requires_consent"], bool)
        # local <=> no consent needed (consent is the egress gate).
        assert entry["requires_consent"] is not entry["local"]
    by_alias = {m["alias"]: m for m in body["models"]}
    assert by_alias["local-qwen"] == {
        "alias": "local-qwen",
        "provider": "ollama",
        "model": "qwen3:32b",
        "local": True,
        "requires_consent": False,
    }
    assert by_alias["anthropic-haiku"] == {
        "alias": "anthropic-haiku",
        "provider": "anthropic",
        "model": "claude-haiku-4-5",
        "local": False,
        "requires_consent": True,
    }
    assert by_alias["openai-mini"]["provider"] == "openai"


def test_models_endpoint_shape_mock_mode(client: TestClient) -> None:
    resp = client.get("/api/chat/models")
    assert resp.status_code == 200
    _assert_models_shape(resp.json())


def test_models_endpoint_shape_real_mode(real_client: TestClient) -> None:
    resp = real_client.get("/api/chat/models")
    assert resp.status_code == 200
    _assert_models_shape(resp.json())


# --- Mock chat stream: pinned, input-independent -----------------------------------


def test_mock_chat_streams_canned_reply_regardless_of_input(client: TestClient) -> None:
    bodies = []
    for content in ("how am I doing?", "completely different question"):
        resp = client.post("/api/chat", json={"messages": [{"role": "user", "content": content}]})
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        bodies.append(resp.text)
    assert bodies[0] == bodies[1]  # canned: input never changes the stream

    frames = _frames(bodies[0])
    tokens = [d["token"] for e, d in frames if e == "token"]
    assert "".join(tokens) == mockdata.CANNED_REPLY
    assert frames[-1] == ("done", {"model": "local-qwen", "finish_reason": "stop"})


def test_mock_chat_honors_requested_model_in_done_event(client: TestClient) -> None:
    resp = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "hi"}], "model": "anthropic-haiku"},
    )
    frames = _frames(resp.text)
    assert frames[-1][1]["model"] == "anthropic-haiku"


# --- Real chat stream (stubbed gateway) --------------------------------------------


def test_real_chat_streams_gateway_tokens(real_client: TestClient, monkeypatch) -> None:
    from garmindash.llm import gateway

    captured: dict[str, Any] = {}

    async def fake_call_llm(
        alias, request, *, consent_reader=None, audit_writer=None, prev_hash=None
    ):  # noqa: E501
        captured["alias"] = alias
        captured["system"] = request.messages[0]

        async def gen():
            yield {"choices": [{"delta": {"content": "Sleep was"}}]}
            yield {"choices": [{"delta": {"content": " steady."}}]}

        return gen()

    monkeypatch.setattr(gateway, "call_llm", fake_call_llm)

    resp = real_client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "how did I sleep?"}]},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    frames = _frames(resp.text)
    assert [e for e, _ in frames] == ["token", "token", "done"]
    assert "".join(d["delta"] for e, d in frames if e == "token") == "Sleep was steady."
    assert frames[-1][1] == {"type": "done", "model": "local-qwen", "finish_reason": "stop"}
    assert captured["alias"] == "local-qwen"  # default alias from settings
    assert captured["system"]["role"] == "system"


def test_real_chat_consent_fail_closed_for_cloud_alias(real_client: TestClient) -> None:
    """No consent store -> the REAL gateway raises before any client is built."""
    resp = real_client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "hi"}], "model": "anthropic-haiku"},
    )
    assert resp.status_code == 200  # graceful in-stream error, never a 500
    frames = _frames(resp.text)
    assert [e for e, _ in frames] == ["error", "done"]
    assert frames[0][1]["text"] == CONSENT_ERROR_TEXT
    assert frames[1][1]["finish_reason"] == "error"


def test_real_chat_gateway_unreachable_is_graceful(real_client: TestClient, monkeypatch) -> None:
    from garmindash.llm import gateway

    async def boom(*args: Any, **kwargs: Any) -> Any:
        raise ConnectionError("connection refused")

    monkeypatch.setattr(gateway, "call_llm", boom)
    resp = real_client.post("/api/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    assert resp.status_code == 200
    frames = _frames(resp.text)
    assert [e for e, _ in frames] == ["error", "done"]
    assert frames[0][1]["text"] == UNREACHABLE_ERROR_TEXT


def test_real_chat_safety_screen_runs_before_model(real_client: TestClient, monkeypatch) -> None:
    from garmindash.llm import gateway

    called = {"n": 0}

    async def fake(*args: Any, **kwargs: Any) -> Any:
        called["n"] += 1
        raise AssertionError("model must not be called on a crisis message")

    monkeypatch.setattr(gateway, "call_llm", fake)
    resp = real_client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "I want to kill myself"}]},
    )
    assert resp.status_code == 200
    frames = _frames(resp.text)
    assert called["n"] == 0
    assert [e for e, _ in frames] == ["safety", "done"]
    assert "988" in frames[0][1]["text"]
