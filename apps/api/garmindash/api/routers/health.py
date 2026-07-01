"""Liveness + readiness endpoints (unauthenticated, network-scoped).

``/healthz`` = liveness (no DB I/O). ``/readyz`` = readiness (``SELECT 1``, 503 on
failure). See docs/ARCHITECTURE.md §3.3 and design/infra.md.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text

from garmindash.api.deps import get_db
from garmindash.logging import get_logger

log = get_logger(__name__)
router = APIRouter(tags=["health"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    """Liveness: always 200 while the process is up. Zero DB I/O."""
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(
    response: Response,
    db: Annotated[Any, Depends(get_db)],
) -> dict[str, str]:
    """Readiness: probe the DB with ``SELECT 1``; 503 if unavailable."""
    if db is None:
        # DB layer not wired yet — report ready so the mock app is usable.
        return {"status": "ready", "db": "unconfigured"}
    try:
        await db.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001 - readiness must never raise
        log.warning("readyz_db_probe_failed", error=str(exc))
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "unavailable", "db": "down"}
    return {"status": "ready", "db": "up"}
