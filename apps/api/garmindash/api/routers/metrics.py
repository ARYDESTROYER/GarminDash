"""Metrics endpoints: timeseries + today snapshot.

Shapes are pinned by BUILD_CONTRACT. Service functions (``_timeseries_service``,
``_today_service``) are the seam a domain will later back with the repository
layer; today they delegate to :mod:`garmindash.mockdata`.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query

from garmindash import mockdata
from garmindash.api.deps import Session, get_db, require_session
from garmindash.api.transform import timeseries_points
from garmindash.config import get_settings
from garmindash.repository import observations as obs_repo

router = APIRouter(prefix="/api/metrics", tags=["metrics"])

Agg = Literal["avg", "min", "max", "raw"]


def _timeseries_service(loinc: str, start: date, end: date, agg: Agg) -> dict[str, object]:
    return mockdata.timeseries_for_loinc(loinc, start=start, end=end, agg=agg)


def _today_service() -> dict[str, object]:
    return mockdata.today_metrics()


@router.get("/timeseries")
async def get_timeseries(
    session: Annotated[Session, Depends(require_session)],
    loinc: Annotated[str, Query(description="LOINC or local code")],
    start: Annotated[date | None, Query()] = None,
    end: Annotated[date | None, Query()] = None,
    agg: Annotated[Agg, Query()] = "raw",
    db: Annotated[Any, Depends(get_db)] = None,
) -> dict[str, object]:
    """`{ loinc, unit, points: [[epoch_ms, value], ...] }`."""
    end = end or mockdata.today()
    start = start or (end - timedelta(days=mockdata.HISTORY_DAYS - 1))
    if not get_settings().use_mock_data and db is not None:
        rows = await obs_repo.get_timeseries(
            db, user_id=session.user_id, loinc_code=loinc, start=start, end=end, agg=agg
        )
        return timeseries_points(rows, loinc)
    return _timeseries_service(loinc, start, end, agg)


@router.get("/today")
async def get_today(
    _session: Annotated[Session, Depends(require_session)],
) -> dict[str, object]:
    """`{ metrics: [...], readiness: {...} }`."""
    return _today_service()
