"""FastAPI application factory.

``create_app()`` wires CORS (localhost web), structlog, the health/readiness
probes, and every domain router. Optional Prometheus instrumentation is gated
behind ``ENABLE_METRICS`` and never published to the host (see design/infra.md).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from garmindash.api.routers import chat, health, labs, metrics, sync
from garmindash.api.routers import settings as settings_router
from garmindash.config import Settings, get_settings
from garmindash.logging import configure_logging, get_logger

log = get_logger(__name__)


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

    app = FastAPI(
        title="GarminDash API",
        version="0.1.0",
        summary="Local-first personal health platform (Garmin + labs, FHIR R4).",
        lifespan=_lifespan,
    )
    app.state.settings = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Health probes (unauthenticated) + domain routers.
    app.include_router(health.router)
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
