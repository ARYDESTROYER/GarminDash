"""Metrics endpoints: timeseries + today snapshot + manual entry.

Shapes are pinned by BUILD_CONTRACT. Service functions (``_timeseries_service``,
``_today_service``) are the seam a domain will later back with the repository
layer; today they delegate to :mod:`garmindash.mockdata`, merged with the
in-process manual-entry store (:mod:`garmindash.api.manual_store`) so
``POST /manual`` is immediately visible with zero infrastructure. In DB mode
manual entries persist through the repository upsert (``source='manual'``,
highest priority) and surface via the normal DB reads.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from garmindash import mockdata
from garmindash.api import manual_store
from garmindash.api.deps import Session, get_db, require_session
from garmindash.api.transform import timeseries_points
from garmindash.config import get_settings
from garmindash.coverage.matrix import CODEABLE, MATRIX
from garmindash.normalize.normalizer import normalize_metric
from garmindash.repository import observations as obs_repo

router = APIRouter(prefix="/api/metrics", tags=["metrics"])

Agg = Literal["avg", "min", "max", "raw"]


class ManualEntryRequest(BaseModel):
    """Body for ``POST /api/metrics/manual``.

    ``value`` is numeric for Quantity metrics and a string token for
    CodeableConcept metrics (e.g. ``garmin.menstrual_phase``). ``unit``, when
    given, MUST equal the metric's canonical UCUM code — no conversion is
    attempted at this boundary. ``effective_time`` defaults to now (UTC).
    """

    metric_key: str
    value: float | str
    unit: str | None = None
    effective_time: datetime | None = None


def _timeseries_service(loinc: str, start: date, end: date, agg: Agg) -> dict[str, object]:
    payload = mockdata.timeseries_for_loinc(loinc, start=start, end=end, agg=agg)
    return manual_store.merge_timeseries(payload, loinc=loinc, start=start, end=end)


def _today_service() -> dict[str, object]:
    return manual_store.merge_today(mockdata.today_metrics(), as_of=mockdata.today())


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


def _validated_manual_point(req: ManualEntryRequest):
    """Validate a manual-entry request against the coverage matrix.

    Raises 422 for an unknown ``metric_key``, a unit that is not the metric's
    canonical UCUM code, or a value whose type contradicts the metric's FHIR
    value type. Returns the built ``NormalizedPoint`` (source='manual').
    """
    defn = MATRIX.get(req.metric_key)
    if defn is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"unknown metric_key {req.metric_key!r}: not in the coverage matrix",
        )
    if req.unit is not None and req.unit != defn.ucum_code:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"unit {req.unit!r} does not match the canonical UCUM code "
                f"{defn.ucum_code!r} for {req.metric_key!r}; submit the canonical unit"
            ),
        )

    value_num: float | None = None
    value_text: str | None = None
    if defn.fhir_value_type == CODEABLE:
        if not isinstance(req.value, str) or not req.value.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{req.metric_key!r} is categorical; value must be a non-empty string",
            )
        value_text = req.value.strip().lower()
    else:
        try:
            value_num = float(req.value)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"{req.metric_key!r} is quantitative; value must be numeric",
            ) from exc

    effective = req.effective_time or datetime.now(UTC)
    if effective.tzinfo is None:
        effective = effective.replace(tzinfo=UTC)
    return normalize_metric(
        req.metric_key,
        value=value_num,
        value_text=value_text,
        effective_time=effective,
        effective_date=effective.date(),
        source="manual",
    )


@router.post("/manual", status_code=status.HTTP_201_CREATED)
async def create_manual_entry(
    req: ManualEntryRequest,
    session: Annotated[Session, Depends(require_session)],
    db: Annotated[Any, Depends(get_db)] = None,
) -> dict[str, object]:
    """Record one manually-entered observation (``source='manual'``).

    Validates ``metric_key`` + ``unit`` against the coverage matrix, builds the
    normalized point, and persists it: repository upsert in DB mode, in-process
    store in mock mode (merged into timeseries/today reads).
    """
    point = _validated_manual_point(req)
    if not get_settings().use_mock_data and db is not None:
        await manual_store.persist_manual_point(db, point, user_id=session.user_id)
        await db.commit()
        persisted = "db"
    else:
        manual_store.add_point(point)
        persisted = "memory"
    return {
        "metric_key": point.metric_key,
        "loinc": point.loinc_code,
        "value": point.value_num if point.value_num is not None else point.value_text,
        "unit": point.unit,
        "effective_time": point.effective_time.isoformat(),
        "source": "manual",
        "persisted": persisted,
    }
