"""Settings endpoints: provider consent + egress transparency.

Consent is the cloud-egress gate (default-off). Egress view surfaces
``is_egress`` audit rows ("what left your device"). See ARCHITECTURE.md §8.7.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from garmindash import mockdata
from garmindash.api.deps import Session, require_session
from garmindash.logging import get_logger

log = get_logger(__name__)
router = APIRouter(prefix="/api/settings", tags=["settings"])


class ConsentEntry(BaseModel):
    """One provider consent toggle."""

    provider: str
    opted_in: bool


def _consent_service() -> list[dict[str, object]]:
    return mockdata.consent()


def _set_consent_service(entries: list[ConsentEntry]) -> list[dict[str, object]]:
    # Mock: echo back the requested state. Real impl writes provider_consent.
    return [{"provider": e.provider, "opted_in": e.opted_in} for e in entries]


def _egress_service() -> dict[str, object]:
    return mockdata.egress_events()


@router.get("/consent")
async def get_consent(
    _session: Annotated[Session, Depends(require_session)],
) -> list[dict[str, object]]:
    """`{ provider, opted_in }[]`."""
    return _consent_service()


@router.put("/consent")
async def put_consent(
    entries: list[ConsentEntry],
    _session: Annotated[Session, Depends(require_session)],
) -> list[dict[str, object]]:
    """Update provider consent toggles; returns the new state."""
    log.info("consent_updated", providers=[e.provider for e in entries])
    return _set_consent_service(entries)


@router.get("/egress")
async def get_egress(
    _session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """`{ events: [{ at, provider, model, host, input_tokens, output_tokens }] }`."""
    return _egress_service()
