"""HTTP middleware: security headers, request-id, and a last-resort error catch.

Wired in ``create_app`` (inside CORS so error responses still get CORS headers):

- :class:`SecurityHeadersMiddleware` stamps every response with
  ``X-Content-Type-Options: nosniff``, ``X-Frame-Options: DENY``,
  ``Referrer-Policy: strict-origin-when-cross-origin``; ``/api/*`` responses
  additionally get ``Cache-Control: no-store`` (PHI must never land in caches).
- :class:`RequestContextMiddleware` attaches a uuid4 request id to
  ``request.state.request_id``, echoes it as ``X-Request-ID``, and binds it into
  structlog contextvars so every log line in the request carries it. It is also
  the global unhandled-exception boundary: any error that escapes routing is
  logged (structured, with the request id) and the client receives
  ``{"detail": "internal error", "request_id": ...}`` with status 500 — never a
  stack trace.

Both are PURE with respect to settings (no config reads) so they behave
identically in every environment.
"""

from __future__ import annotations

import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from garmindash.logging import get_logger

log = get_logger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
}


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Stamp defensive headers on every response; no-store on ``/api/*``."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        response = await call_next(request)
        for name, value in _SECURITY_HEADERS.items():
            response.headers[name] = value
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Request-id propagation + global unhandled-exception boundary."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)
        try:
            response = await call_next(request)
        except Exception:
            # Last-resort boundary: log the traceback server-side, return an
            # opaque JSON body. The client never sees exception details.
            log.exception(
                "unhandled_exception",
                method=request.method,
                path=request.url.path,
            )
            response = JSONResponse(
                status_code=500,
                content={"detail": "internal error", "request_id": request_id},
            )
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
        response.headers[REQUEST_ID_HEADER] = request_id
        return response
