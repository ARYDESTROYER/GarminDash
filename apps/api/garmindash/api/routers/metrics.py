"""Metrics endpoints: timeseries + today snapshot.

Shapes are pinned by BUILD_CONTRACT. Service functions (``_timeseries_service``,
``_today_service``) are the seam a domain will later back with the repository
layer; today they delegate to :mod:`garmindash.mockdata`.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from garmindash import mockdata
from garmindash.api.deps import Session, require_session

router = APIRouter(prefix="/api/metrics", tags=["metrics"])

Agg = Literal["avg", "min", "max", "raw"]


def _timeseries_service(loinc: str, start: date, end: date, agg: Agg) -> dict[str, object]:
    return mockdata.timeseries_for_loinc(loinc, start=start, end=end, agg=agg)


def _today_service() -> dict[str, object]:
    return mockdata.today_metrics()


@router.get("/timeseries")
async def get_timeseries(
    _session: Annotated[Session, Depends(require_session)],
    loinc: Annotated[str, Query(description="LOINC or local code")],
    start: Annotated[date | None, Query()] = None,
    end: Annotated[date | None, Query()] = None,
    agg: Annotated[Agg, Query()] = "raw",
) -> dict[str, object]:
    """`{ loinc, unit, points: [[epoch_ms, value], ...] }`."""
    end = end or mockdata.today()
    start = start or (end - timedelta(days=mockdata.HISTORY_DAYS - 1))
    return _timeseries_service(loinc, start, end, agg)


@router.get("/today")
async def get_today(
    _session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """`{ metrics: [...], readiness: {...} }`."""
    return _today_service()
