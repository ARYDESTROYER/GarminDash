"""Shared FastAPI dependencies: session auth + DB session.

``require_session`` enforces auth on EVERY route (never rely on middleware alone;
see docs/ARCHITECTURE.md §11.4). It reads an iron-session-style signed cookie.
The signature check is stubbed here (structured, not yet cryptographic) because
the Next.js frontend owns iron-session; the seam is intentional and clearly
marked so the real verifier can drop in without touching call sites.

``get_db`` yields an async SQLAlchemy session. The engine/session factory live in
``db/base.py`` (owned by the DB agent); until that lands this dependency yields
``None`` so mock-backed routers run without a database.
"""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from fastapi import Cookie, HTTPException, status

from garmindash.config import get_settings
from garmindash.logging import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class Session:
    """Authenticated single-user session context."""

    user_id: int
    username: str


def _verify_cookie(raw: str | None) -> Session | None:
    """Validate an iron-session-style cookie.

    STUB: iron-session seals cookies as ``Fe26.2*...``. Real verification (AEAD
    unseal with ``SESSION_SECRET``) is owned by the auth domain. Here we accept a
    structurally-valid sealed cookie in dev so the app is runnable; in prod an
    unverified cookie is rejected (fail-closed).
    """
    settings = get_settings()
    if not raw:
        return None
    looks_sealed = raw.startswith("Fe26.2") or raw.startswith("gd.session.")
    if not looks_sealed:
        return None
    if settings.is_prod:
        # Real crypto verification required in prod; stub refuses to fake it.
        log.warning("session_verify_stub_rejected_in_prod")
        return None
    return Session(user_id=1, username="owner")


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
    """Yield an async DB session, or ``None`` until ``db/base.py`` lands.

    Import is deferred so the API package stays import-clean without SQLAlchemy
    engine wiring present.
    """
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
