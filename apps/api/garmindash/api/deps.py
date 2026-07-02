"""Shared FastAPI dependencies: session auth + DB session.

``require_session`` enforces auth on EVERY route (never rely on middleware alone;
see docs/ARCHITECTURE.md §11.4). Sessions are our own HMAC-signed tokens — NOT
iron-session ``Fe26.2*`` seals (the architecture doc's iron-session note applies
to the original Next.js-owned design; this backend mints and verifies its own
cookies so the two never need to share seal formats).

Token format::

    gd.session.<b64url(payload)>.<b64url(sig)>

where ``payload`` is JSON ``{"user_id": int, "username": str, "exp": unix}`` and
``sig = HMAC-SHA256(session_secret, payload_bytes)``. Verification is fail-closed:
wrong prefix, malformed base64/JSON, wrong signature (constant-time compare), or
``exp <= now`` all yield ``None``. The mint/verify helpers are PURE (secret and
clock passed in) so they unit-test without settings or wall clocks.

Dev/test keep the anonymous fallback: with no (valid) cookie, ``require_session``
returns the ``dev`` user so the mock app runs with zero setup. Prod accepts only
validly-signed, unexpired cookies.

``get_db`` yields an async SQLAlchemy session. The engine/session factory live in
``db/base.py`` (owned by the DB agent); until that lands this dependency yields
``None`` so mock-backed routers run without a database.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import sys
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from fastapi import Cookie, HTTPException, status

from garmindash.config import get_settings
from garmindash.logging import get_logger

log = get_logger(__name__)

SESSION_TOKEN_PREFIX = "gd.session."


@dataclass(frozen=True)
class Session:
    """Authenticated single-user session context."""

    user_id: int
    username: str


def _b64url_encode(raw: bytes) -> str:
    """URL-safe base64 without padding (cookie-value friendly)."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    """Inverse of :func:`_b64url_encode`; raises ``binascii.Error`` on garbage."""
    padded = text + "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _sign(secret: str, payload: bytes) -> bytes:
    return hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).digest()


def mint_session_token(session: Session, *, secret: str, expires_at: float) -> str:
    """PURE: mint a signed ``gd.session.*`` token expiring at unix ``expires_at``."""
    payload = json.dumps(
        {"user_id": session.user_id, "username": session.username, "exp": int(expires_at)},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    sig = _sign(secret, payload)
    return f"{SESSION_TOKEN_PREFIX}{_b64url_encode(payload)}.{_b64url_encode(sig)}"


def verify_session_token(token: str | None, *, secret: str, now: float) -> Session | None:
    """PURE: verify a ``gd.session.*`` token; ``None`` on ANY defect (fail-closed).

    Rejects: missing/empty, wrong prefix, wrong segment count, malformed base64,
    signature mismatch (``hmac.compare_digest``, constant-time), malformed JSON,
    wrong payload field types, and ``exp <= now``.
    """
    if not token or not token.startswith(SESSION_TOKEN_PREFIX):
        return None
    parts = token[len(SESSION_TOKEN_PREFIX) :].split(".")
    if len(parts) != 2:
        return None
    try:
        payload = _b64url_decode(parts[0])
        sig = _b64url_decode(parts[1])
    except (binascii.Error, ValueError):
        return None
    if not hmac.compare_digest(sig, _sign(secret, payload)):
        return None
    try:
        claims = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(claims, dict):
        return None
    user_id = claims.get("user_id")
    username = claims.get("username")
    exp = claims.get("exp")
    if not isinstance(user_id, int) or isinstance(user_id, bool):
        return None
    if not isinstance(username, str):
        return None
    if not isinstance(exp, (int, float)) or isinstance(exp, bool):
        return None
    if exp <= now:
        return None
    return Session(user_id=user_id, username=username)


def _verify_cookie(raw: str | None) -> Session | None:
    """Verify the session cookie against the configured secret (I/O-free wrapper)."""
    settings = get_settings()
    return verify_session_token(raw, secret=settings.session_secret, now=time.time())


async def require_session(
    session_cookie: str | None = Cookie(default=None, alias="garmindash_session"),
) -> Session:
    """Dependency enforcing an authenticated session on a route handler."""
    settings = get_settings()
    # Dev/test convenience: allow anonymous access when auth is not yet wired.
    if settings.is_dev or settings.environment == "test":
        return _verify_cookie(session_cookie) or Session(user_id=1, username="dev")
    verified = _verify_cookie(session_cookie)
    if verified is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="authentication required",
            headers={"WWW-Authenticate": "cookie"},
        )
    return verified


async def get_db() -> AsyncIterator[Any]:
    """Yield an async DB session, or ``None`` when no database is in play.

    Mock mode (``USE_MOCK_DATA=true``, the default) never touches the engine:
    routers serve deterministic mock data, and creating an engine here would
    only poison readiness probes with a DSN that points nowhere. Import is
    deferred so the API package stays import-clean without SQLAlchemy engine
    wiring present.
    """
    if get_settings().use_mock_data:
        yield None
        return
    try:
        from garmindash.db.base import get_session
    except ImportError:
        yield None
        return
    cm = get_session()
    try:
        session = await cm.__aenter__()
    except Exception as exc:  # noqa: BLE001 - engine/driver may be absent in mock mode
        log.debug("get_db_unconfigured", error=str(exc))
        yield None
        return
    try:
        yield session
    except BaseException:
        if not await cm.__aexit__(*sys.exc_info()):
            raise
    else:
        await cm.__aexit__(None, None, None)
