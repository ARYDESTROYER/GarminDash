"""Auth endpoints: login / logout / current-session (single-user, cookie-based).

Contract (see docs/ARCHITECTURE.md §11.4):

- ``POST /api/auth/login`` ``{"password": str}`` → 200 ``{"user": {"username"}}``
  and sets the ``garmindash_session`` cookie (HttpOnly, SameSite=Lax, Secure in
  prod, 30-day max-age). 401 on a wrong password. In prod an EMPTY configured
  ``OWNER_PASSWORD`` means login is disabled → 503 with a remediation hint
  (fail-closed: no password can never mean passwordless access). In dev/test the
  configured password OR the default dev password ``dev`` is accepted.
- ``POST /api/auth/logout`` → 200 ``{"ok": true}`` and clears the cookie.
- ``GET /api/auth/session`` → 200 ``{"user": {"username"}}`` or 401 (in dev the
  anonymous fallback session is reported, matching every other route).

Password comparison uses ``hmac.compare_digest`` (constant-time). Tokens are
minted by the PURE helpers in ``garmindash.api.deps``.
"""

from __future__ import annotations

import hmac
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel

from garmindash.api.deps import Session, mint_session_token, require_session
from garmindash.config import get_settings
from garmindash.logging import get_logger

log = get_logger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])

# Single-user identity: one owner account, no user table.
OWNER_SESSION = Session(user_id=1, username="owner")
DEV_FALLBACK_PASSWORD = "dev"
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60  # 30 days


class LoginRequest(BaseModel):
    """Login body: the single-user owner password."""

    password: str


def _password_ok(candidate: str) -> bool:
    """Constant-time password check against settings (dev also accepts 'dev')."""
    settings = get_settings()
    configured = settings.owner_password
    ok = bool(configured) and hmac.compare_digest(
        candidate.encode("utf-8"), configured.encode("utf-8")
    )
    if not settings.is_prod:
        ok = ok or hmac.compare_digest(
            candidate.encode("utf-8"), DEV_FALLBACK_PASSWORD.encode("utf-8")
        )
    return ok


def _set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.is_prod,
    )


@router.post("/login")
async def login(body: LoginRequest, response: Response) -> dict[str, object]:
    """Verify the owner password; on success set the signed session cookie."""
    settings = get_settings()
    if settings.is_prod and not settings.owner_password:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "login is disabled: OWNER_PASSWORD is not configured. "
                "Set OWNER_PASSWORD in the API environment to enable sign-in."
            ),
        )
    if not _password_ok(body.password):
        log.warning("login_rejected")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid credentials",
        )
    token = mint_session_token(
        OWNER_SESSION,
        secret=settings.session_secret,
        expires_at=time.time() + SESSION_TTL_SECONDS,
    )
    _set_session_cookie(response, token)
    log.info("login_succeeded", username=OWNER_SESSION.username)
    return {"user": {"username": OWNER_SESSION.username}}


@router.post("/logout")
async def logout(response: Response) -> dict[str, object]:
    """Clear the session cookie (idempotent; no auth required)."""
    settings = get_settings()
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.is_prod,
    )
    return {"ok": True}


@router.get("/session")
async def current_session(
    session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Return the authenticated session, or 401 (raised by ``require_session``)."""
    return {"user": {"username": session.username}}
