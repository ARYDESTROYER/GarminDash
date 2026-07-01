"""Sync endpoints: surface Garmin sync watermark/status; trigger a run.

The real trigger is owned by the Garmin ingestion domain (sync-worker). Here the
POST returns the current mock state so the Today/Settings pages are wired.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from garmindash import mockdata
from garmindash.api.deps import Session, require_session
from garmindash.config import get_settings

router = APIRouter(prefix="/api/sync", tags=["sync"])


def _status_service() -> dict[str, object]:
    return mockdata.sync_state()


@router.get("/status")
async def get_sync_status(
    _session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Current sync watermark + last-run status."""
    return _status_service()


@router.post("")
async def trigger_sync(
    _session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Request a sync run (no-op unless ``ENABLE_SYNC``); echoes status."""
    settings = get_settings()
    state = _status_service()
    return {"enqueued": settings.enable_sync, **state}
