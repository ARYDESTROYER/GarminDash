"""Labs endpoints: analyte listing + HITL verify transition.

Shapes pinned by BUILD_CONTRACT. Verify maps to an ``Observation.status``
transition (final|amended|entered-in-error); mock impl echoes the transition.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from garmindash import mockdata
from garmindash.api.deps import Session, require_session

router = APIRouter(prefix="/api/labs", tags=["labs"])

VerifyStatus = Literal["final", "amended", "entered-in-error"]


class VerifyRequest(BaseModel):
    """Body for ``POST /api/labs/{id}/verify``."""

    status: VerifyStatus
    value: float | None = None
    unit: str | None = None


def _labs_service(panel: str | None, status: str | None) -> dict[str, object]:
    return mockdata.lab_results(panel=panel, status=status)


def _verify_service(result_id: str, req: VerifyRequest) -> dict[str, object]:
    return {
        "id": result_id,
        "verification_status": req.status,
        "value": req.value,
        "unit": req.unit,
    }


@router.get("")
async def list_labs(
    _session: Annotated[Session, Depends(require_session)],
    panel: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
) -> dict[str, object]:
    """`{ results: [{ analyte_code, display, value, unit, ... }] }`."""
    return _labs_service(panel, status)


@router.post("/{result_id}/verify")
async def verify_lab(
    result_id: str,
    req: VerifyRequest,
    _session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """Transition a lab result's verification status (HITL)."""
    return _verify_service(result_id, req)
