"""FastAPI application factory.

``create_app()`` wires CORS (localhost web), security-header + request-id
middleware, structlog, the health/readiness probes, and every domain router
(including auth). Optional Prometheus instrumentation is gated behind
``ENABLE_METRICS`` and never published to the host (see design/infra.md).

Prod fail-closed startup guard: creating a prod app with the dev-default or a
<32-byte ``SESSION_SECRET`` raises immediately — the config docstring promises
this and session cookies are only as strong as this HMAC key.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from garmindash.api.middleware import RequestContextMiddleware, SecurityHeadersMiddleware
from garmindash.api.routers import auth, chat, health, labs, metrics, sync
from garmindash.api.routers import settings as settings_router
from garmindash.config import DEV_SESSION_SECRET, Settings, get_settings
from garmindash.logging import configure_logging, get_logger

log = get_logger(__name__)


def _enforce_session_secret(settings: Settings) -> None:
    """Refuse to start a prod app with a weak/default SESSION_SECRET (§11.4)."""
    if not settings.is_prod:
        return
    if settings.session_secret == DEV_SESSION_SECRET:
        raise RuntimeError(
            "refusing to start in prod: SESSION_SECRET is the insecure dev default. "
            "Set SESSION_SECRET to a random value of at least 32 bytes "
            "(e.g. `openssl rand -base64 48`)."
        )
    if len(settings.session_secret.encode("utf-8")) < 32:
        raise RuntimeError(
            "refusing to start in prod: SESSION_SECRET is shorter than 32 bytes. "
            "Set SESSION_SECRET to a random value of at least 32 bytes "
            "(e.g. `openssl rand -base64 48`)."
        )


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    log.info("api_startup", environment=settings.environment, egress=settings.enable_egress)
    yield
    log.info("api_shutdown")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and return the configured FastAPI application."""
    configure_logging()
    settings = settings or get_settings()
    _enforce_session_secret(settings)

    app = FastAPI(
        title="GarminDash API",
        version="0.1.0",
        summary="Local-first personal health platform (Garmin + labs, FHIR R4).",
        lifespan=_lifespan,
    )
    app.state.settings = settings

    # Middleware stack, outermost first: CORS -> security headers -> request
    # context (last added = outermost, so registration order is reversed). The
    # request-context layer is innermost so its 500 responses still pass
    # through the security-header and CORS layers on the way out.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Health probes (unauthenticated) + auth + domain routers.
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(metrics.router)
    app.include_router(labs.router)
    app.include_router(chat.router)
    app.include_router(sync.router)
    app.include_router(settings_router.router)

    if settings.enable_metrics:
        _instrument(app)

    return app


def _instrument(app: FastAPI) -> None:
    """Attach Prometheus instrumentation (import-guarded, opt-in)."""
    try:
        from prometheus_fastapi_instrumentator import Instrumentator
    except ImportError:
        log.warning("metrics_enabled_but_instrumentator_missing")
        return
    Instrumentator().instrument(app).expose(app, include_in_schema=False)


# Uvicorn target: ``garmindash.app:app``.
app = create_app()
