"""Manual metric-entry storage, mode-split (``POST /api/metrics/manual``).

``source='manual'`` is human-anchored truth and carries the highest source
priority (see :data:`garmindash.repository.idempotency.SOURCE_PRIORITY`), so a
manual value can never be clobbered by a Garmin re-sync.

Two persistence modes mirror the labs upload store:

* **DB mode** — :func:`persist_manual_point` writes a ``raw_payloads``
  provenance row (``observation.raw_ingestion_id`` is a NOT NULL FK) and then
  funnels the point through the same priority-guarded
  :func:`~garmindash.repository.observations.upsert_points` as every other
  source. DB-backed reads pick manual rows up automatically.
* **Mock mode** — points live in an in-process store (single-user,
  single-process app) that ``GET /api/metrics/timeseries`` and
  ``GET /api/metrics/today`` merge in, so manual entry works with zero
  infrastructure.

Heavy imports (hashlib/json/SQLAlchemy) are guarded inside the DB function; the
mock-store helpers are pure and unit-tested directly.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Any

import structlog

from garmindash.coverage.matrix import MATRIX

if TYPE_CHECKING:
    from garmindash.normalize.normalizer import NormalizedPoint

log = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Mock-mode in-process store (module-level; single-user, single-process app).
# ---------------------------------------------------------------------------
_POINTS: list[NormalizedPoint] = []


def reset_store() -> None:
    """Clear the mock-mode manual store (tests)."""
    _POINTS.clear()


def add_point(point: NormalizedPoint) -> None:
    """Record one manual point in the in-process store (mock mode)."""
    _POINTS.append(point)
    log.info("manual_point_stored_memory", metric_key=point.metric_key)


def stored_points() -> list[NormalizedPoint]:
    """All manual points recorded this process (insertion order)."""
    return list(_POINTS)


def _epoch_ms(point: NormalizedPoint) -> int:
    return int(point.effective_time.timestamp() * 1000)


def merge_timeseries(
    payload: dict[str, Any], *, loinc: str, start: date, end: date
) -> dict[str, Any]:
    """Merge manual points for ``loinc`` within ``[start, end]`` into a series.

    ``payload`` is the mock timeseries shape ``{loinc, unit, points}``; manual
    numeric points for the same code are appended and the series re-sorted by
    epoch so the frontend plots one clean line.
    """
    manual = [
        [_epoch_ms(p), p.value_num]
        for p in _POINTS
        if p.loinc_code == loinc and p.value_num is not None and start <= p.effective_date <= end
    ]
    if manual:
        points = list(payload.get("points") or []) + manual
        points.sort(key=lambda pair: pair[0])
        payload = {**payload, "points": points}
    return payload


def merge_today(payload: dict[str, Any], *, as_of: date) -> dict[str, Any]:
    """Merge manual points dated ``as_of`` into the Today KPI cards.

    A manual point overrides the mock card with the same ``metric_key`` (manual
    has the highest precedence); a manual point for a metric with no card yet is
    appended as a new card built from its coverage-matrix row. When several
    manual points share a key, the latest ``effective_time`` wins.
    """
    todays: dict[str, NormalizedPoint] = {}
    for p in _POINTS:
        if p.effective_date != as_of:
            continue
        prev = todays.get(p.metric_key)
        if prev is None or p.effective_time >= prev.effective_time:
            todays[p.metric_key] = p
    if not todays:
        return payload

    cards = [dict(c) for c in payload.get("metrics") or []]
    by_key = {c.get("metric_key"): c for c in cards}
    for metric_key, p in todays.items():
        defn = MATRIX[metric_key]
        card = by_key.get(metric_key)
        value: Any = p.value_num if p.value_num is not None else p.value_text
        if card is not None:
            card["value"] = value
            card["as_of"] = p.effective_time.isoformat()
        else:
            cards.append(
                {
                    "metric_key": metric_key,
                    "loinc": defn.code,
                    "display": defn.display,
                    "value": value,
                    "unit": defn.ucum_code or "",
                    "as_of": p.effective_time.isoformat(),
                    "delta_7d": None,
                    "is_official": defn.is_official,
                }
            )
    return {**payload, "metrics": cards}


# ---------------------------------------------------------------------------
# DB mode
# ---------------------------------------------------------------------------
async def persist_manual_point(session: Any, point: NormalizedPoint, *, user_id: int) -> int:
    """Persist one manual point: ``raw_payloads`` provenance row + upsert.

    Returns rows written (0 when the priority guard blocked — cannot happen for
    manual vs. device sources, since manual holds the top priority). The caller
    owns the transaction commit.
    """
    import hashlib
    import json

    from sqlalchemy import text as _text

    from garmindash.repository.observations import upsert_points

    body = json.dumps(
        {
            "metric_key": point.metric_key,
            "value_num": point.value_num,
            "value_text": point.value_text,
            "unit": point.unit,
            "effective_time": point.effective_time.isoformat(),
            "user_id": user_id,
        },
        sort_keys=True,
    )
    content_hash = hashlib.sha256(body.encode("utf-8")).digest()
    inserted = await session.execute(
        _text(
            "INSERT INTO raw_payloads (content_hash, metric, source_date, source, payload_json) "
            "VALUES (:hash, :metric, :source_date, 'manual', CAST(:payload AS jsonb)) "
            "ON CONFLICT (content_hash) DO NOTHING RETURNING id"
        ),
        {
            "hash": content_hash,
            "metric": point.metric_key,
            "source_date": point.effective_date,
            "payload": body,
        },
    )
    raw_id = inserted.scalar_one_or_none()
    if raw_id is None:
        existing = await session.execute(
            _text("SELECT id FROM raw_payloads WHERE content_hash = :hash"),
            {"hash": content_hash},
        )
        raw_id = existing.scalar_one()
    written = await upsert_points(session, [point], user_id=user_id, raw_ingestion_id=int(raw_id))
    log.info("manual_point_persisted_db", metric_key=point.metric_key, written=written)
    return written
