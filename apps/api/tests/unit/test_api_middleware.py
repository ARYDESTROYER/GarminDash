"""Middleware tests: security headers, request-id propagation, error boundary.

Uses a throwaway app with two extra routes (one echoing ``request.state``, one
raising) so the unhandled-exception path and state propagation are observable
without touching domain routers.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from garmindash.app import create_app
from garmindash.config import get_settings


def _app_with_probes() -> FastAPI:
    app = create_app()

    @app.get("/api/echo-request-id")
    async def echo_request_id(request: Request) -> dict[str, str]:
        return {"state_request_id": request.state.request_id}

    @app.get("/api/boom")
    async def boom() -> None:
        raise RuntimeError("kaboom: secret internals must not leak")

    return app


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    get_settings.cache_clear()
    with TestClient(_app_with_probes()) as client:
        yield client
    get_settings.cache_clear()


def test_security_headers_on_every_response(client: TestClient) -> None:
    for path in ("/healthz", "/api/metrics/today"):
        resp = client.get(path)
        assert resp.headers["x-content-type-options"] == "nosniff", path
        assert resp.headers["x-frame-options"] == "DENY", path
        assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin", path


def test_cache_control_no_store_only_on_api_paths(client: TestClient) -> None:
    assert client.get("/api/metrics/today").headers["cache-control"] == "no-store"
    assert client.get("/api/labs").headers["cache-control"] == "no-store"
    assert "cache-control" not in client.get("/healthz").headers


def test_request_id_header_present_unique_and_valid_uuid(client: TestClient) -> None:
    rid_a = client.get("/healthz").headers["x-request-id"]
    rid_b = client.get("/healthz").headers["x-request-id"]
    assert rid_a != rid_b
    uuid.UUID(rid_a)  # raises if not a valid uuid
    uuid.UUID(rid_b)


def test_request_id_attached_to_request_state(client: TestClient) -> None:
    resp = client.get("/api/echo-request-id")
    assert resp.status_code == 200
    assert resp.json()["state_request_id"] == resp.headers["x-request-id"]


def test_unhandled_exception_returns_opaque_500_with_request_id(client: TestClient) -> None:
    resp = client.get("/api/boom")
    assert resp.status_code == 500
    body = resp.json()
    assert body["detail"] == "internal error"
    assert body["request_id"] == resp.headers["x-request-id"]
    # Never a stack trace or exception detail in the client-visible body.
    assert "kaboom" not in resp.text
    assert "Traceback" not in resp.text
    assert "RuntimeError" not in resp.text


def test_error_responses_still_carry_security_headers(client: TestClient) -> None:
    resp = client.get("/api/boom")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["cache-control"] == "no-store"


def test_http_exceptions_pass_through_untouched(client: TestClient) -> None:
    # 404s are normal routing results, not "unhandled errors".
    resp = client.get("/api/definitely-not-a-route")
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not Found"}
    assert "x-request-id" in resp.headers
