"""Auth API tests: login/logout/session contract, prod enforcement, secret guard.

Prod-flavored tests drive settings through the environment (monkeypatch +
``get_settings.cache_clear``) because dependencies read the cached global
settings at request time. Every fixture restores the cache on teardown so the
module-scoped dev clients used elsewhere in the suite stay unaffected.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from garmindash.app import create_app
from garmindash.config import DEV_SESSION_SECRET, Settings, get_settings

STRONG_SECRET = "prod-secret-abcdefghijklmnopqrstuvwxyz-0123456789"
PROD_PASSWORD = "correct horse battery staple"


@pytest.fixture
def dev_client() -> Iterator[TestClient]:
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        yield client
    get_settings.cache_clear()


@pytest.fixture
def prod_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("ENVIRONMENT", "prod")
    monkeypatch.setenv("SESSION_SECRET", STRONG_SECRET)
    monkeypatch.setenv("OWNER_PASSWORD", PROD_PASSWORD)
    get_settings.cache_clear()
    # https base_url: prod cookies are Secure, and the test cookie jar honors that.
    with TestClient(create_app(), base_url="https://testserver") as client:
        yield client
    get_settings.cache_clear()


@pytest.fixture
def prod_client_no_password(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("ENVIRONMENT", "prod")
    monkeypatch.setenv("SESSION_SECRET", STRONG_SECRET)
    monkeypatch.delenv("OWNER_PASSWORD", raising=False)
    get_settings.cache_clear()
    with TestClient(create_app(), base_url="https://testserver") as client:
        yield client
    get_settings.cache_clear()


# --- Dev behavior ---------------------------------------------------------


def test_dev_login_accepts_default_dev_password(dev_client: TestClient) -> None:
    resp = dev_client.post("/api/auth/login", json={"password": "dev"})
    assert resp.status_code == 200
    assert resp.json() == {"user": {"username": "owner"}}
    set_cookie = resp.headers["set-cookie"].lower()
    assert "garmindash_session=gd.session." in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" not in set_cookie  # dev runs on plain http://localhost


def test_dev_login_accepts_configured_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OWNER_PASSWORD", "hunter2-but-long")
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            assert (
                client.post("/api/auth/login", json={"password": "hunter2-but-long"}).status_code
                == 200
            )
            # Default dev password still accepted alongside the configured one.
            assert client.post("/api/auth/login", json={"password": "dev"}).status_code == 200
    finally:
        get_settings.cache_clear()


def test_dev_login_wrong_password_401(dev_client: TestClient) -> None:
    resp = dev_client.post("/api/auth/login", json={"password": "wrong"})
    assert resp.status_code == 401
    assert resp.json()["detail"] == "invalid credentials"


def test_dev_session_endpoint_reports_anonymous_fallback(dev_client: TestClient) -> None:
    # No cookie: dev anonymous fallback keeps every route (incl. this) usable.
    resp = dev_client.get("/api/auth/session")
    assert resp.status_code == 200
    assert resp.json() == {"user": {"username": "dev"}}


def test_dev_session_reflects_logged_in_owner(dev_client: TestClient) -> None:
    dev_client.post("/api/auth/login", json={"password": "dev"})
    resp = dev_client.get("/api/auth/session")
    assert resp.status_code == 200
    assert resp.json() == {"user": {"username": "owner"}}


def test_dev_anonymous_route_access_preserved(dev_client: TestClient) -> None:
    assert dev_client.get("/api/metrics/today").status_code == 200


# --- Prod behavior --------------------------------------------------------


def test_prod_login_disabled_without_password_503(
    prod_client_no_password: TestClient,
) -> None:
    resp = prod_client_no_password.post("/api/auth/login", json={"password": "anything"})
    assert resp.status_code == 503
    assert "OWNER_PASSWORD" in resp.json()["detail"]


def test_prod_rejects_dev_fallback_password(prod_client: TestClient) -> None:
    assert prod_client.post("/api/auth/login", json={"password": "dev"}).status_code == 401


def test_prod_routes_401_without_cookie(prod_client: TestClient) -> None:
    assert prod_client.get("/api/auth/session").status_code == 401
    assert prod_client.get("/api/metrics/today").status_code == 401
    assert prod_client.get("/api/labs").status_code == 401


def test_prod_login_sets_secure_cookie_and_grants_access(prod_client: TestClient) -> None:
    resp = prod_client.post("/api/auth/login", json={"password": PROD_PASSWORD})
    assert resp.status_code == 200
    assert resp.json() == {"user": {"username": "owner"}}
    set_cookie = resp.headers["set-cookie"].lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert "secure" in set_cookie
    assert f"max-age={30 * 24 * 60 * 60}" in set_cookie

    # Cookie jar now carries the signed session: protected routes open up.
    assert prod_client.get("/api/auth/session").json() == {"user": {"username": "owner"}}
    assert prod_client.get("/api/metrics/today").status_code == 200


def test_prod_tampered_cookie_rejected(prod_client: TestClient) -> None:
    prod_client.post("/api/auth/login", json={"password": PROD_PASSWORD})
    token = prod_client.cookies["garmindash_session"]
    tampered = token[:-2] + ("AA" if token[-2:] != "AA" else "BB")
    prod_client.cookies.set("garmindash_session", tampered)
    assert prod_client.get("/api/auth/session").status_code == 401


def test_prod_garbage_and_fe26_cookies_rejected(prod_client: TestClient) -> None:
    for bad in ("garbage", "Fe26.2**aa*bb*cc*dd*ee", "gd.session.b0d1.b0d2"):
        prod_client.cookies.set("garmindash_session", bad)
        resp = prod_client.get("/api/auth/session")
        assert resp.status_code == 401, bad


def test_prod_logout_clears_session(prod_client: TestClient) -> None:
    prod_client.post("/api/auth/login", json={"password": PROD_PASSWORD})
    assert prod_client.get("/api/auth/session").status_code == 200
    resp = prod_client.post("/api/auth/logout")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    assert prod_client.get("/api/auth/session").status_code == 401


# --- SESSION_SECRET startup guard ------------------------------------------


def test_prod_refuses_dev_default_secret() -> None:
    settings = Settings(environment="prod", session_secret=DEV_SESSION_SECRET)
    with pytest.raises(RuntimeError, match="dev default"):
        create_app(settings)


def test_prod_refuses_short_secret() -> None:
    settings = Settings(environment="prod", session_secret="too-short")
    with pytest.raises(RuntimeError, match="32 bytes"):
        create_app(settings)


def test_prod_starts_with_strong_secret() -> None:
    settings = Settings(environment="prod", session_secret=STRONG_SECRET)
    app = create_app(settings)
    assert app.state.settings.is_prod


def test_dev_allows_default_secret() -> None:
    settings = Settings(environment="dev", session_secret=DEV_SESSION_SECRET)
    assert create_app(settings) is not None
