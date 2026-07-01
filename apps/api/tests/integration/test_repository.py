"""Integration tests for the repository layer (require docker/TimescaleDB).

Marked ``@pytest.mark.integration`` and skipped locally without docker. Exercises:
upsert idempotency + priority guard, lab dedup uniqueness, trend status filter,
and audit append-only hash chaining against a real Postgres.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def _point(
    *,
    loinc_code="8867-4",
    value_num,
    source,
    effective_date=date(2026, 6, 1),
    metric_key="garmin.heart_rate",
):
    """Build a minimal NormalizedPoint (imported lazily to keep collection light)."""
    from garmindash.normalize.normalizer import NormalizedPoint

    return NormalizedPoint(
        metric_key=metric_key,
        loinc_code=loinc_code,
        code_system="http://loinc.org",
        value_num=value_num,
        value_text=None,
        unit="/min",
        category="vital-signs",
        effective_time=datetime(2026, 6, 1, 8, 0, tzinfo=UTC),
        effective_date=effective_date,
        source=source,
        is_official=True,
    )


async def _fetch_value(session, *, loinc_code, effective_date, user_id=1):
    from sqlalchemy import text

    result = await session.execute(
        text(
            "SELECT value_num, source, source_priority FROM observation "
            "WHERE loinc_code = :c AND effective_date = :d AND user_id = :u"
        ),
        {"c": loinc_code, "d": effective_date, "u": user_id},
    )
    return result.one()


# --------------------------------------------------------------------------- #
# Observation upsert: idempotency + priority guard
# --------------------------------------------------------------------------- #


async def test_upsert_is_idempotent(session, raw_ingestion_id):
    from garmindash.repository.observations import upsert_points

    pt = _point(value_num=60.0, source="connect_api")
    await upsert_points(session, [pt], user_id=1, raw_ingestion_id=raw_ingestion_id)
    await upsert_points(session, [pt], user_id=1, raw_ingestion_id=raw_ingestion_id)

    from sqlalchemy import text

    count = await session.execute(
        text("SELECT count(*) FROM observation WHERE loinc_code = '8867-4'")
    )
    assert count.scalar_one() == 1


async def test_priority_guard_blocks_lower_priority(session, raw_ingestion_id):
    from garmindash.repository.observations import upsert_points

    # connect_api (20) writes first.
    await upsert_points(
        session,
        [_point(value_num=60.0, source="connect_api")],
        user_id=1,
        raw_ingestion_id=raw_ingestion_id,
    )
    # gdpr_export (10) must NOT overwrite it.
    written = await upsert_points(
        session,
        [_point(value_num=999.0, source="gdpr_export")],
        user_id=1,
        raw_ingestion_id=raw_ingestion_id,
    )
    assert written == 0
    row = await _fetch_value(session, loinc_code="8867-4", effective_date=date(2026, 6, 1))
    assert row.value_num == 60.0
    assert row.source == "connect_api"


async def test_priority_guard_allows_higher_priority(session, raw_ingestion_id):
    from garmindash.repository.observations import upsert_points

    await upsert_points(
        session,
        [_point(value_num=60.0, source="gdpr_export")],
        user_id=1,
        raw_ingestion_id=raw_ingestion_id,
    )
    # manual (30) overwrites gdpr (10).
    written = await upsert_points(
        session,
        [_point(value_num=61.0, source="manual")],
        user_id=1,
        raw_ingestion_id=raw_ingestion_id,
    )
    assert written == 1
    row = await _fetch_value(session, loinc_code="8867-4", effective_date=date(2026, 6, 1))
    assert row.value_num == 61.0
    assert row.source == "manual"


async def test_get_timeseries_and_snapshot(session, raw_ingestion_id):
    from garmindash.repository.observations import (
        get_timeseries,
        get_today_snapshot,
        upsert_points,
    )

    await upsert_points(
        session,
        [
            _point(value_num=60.0, source="connect_api", effective_date=date(2026, 6, 1)),
            _point(value_num=62.0, source="connect_api", effective_date=date(2026, 6, 2)),
        ],
        user_id=1,
        raw_ingestion_id=raw_ingestion_id,
    )
    series = await get_timeseries(
        session,
        user_id=1,
        loinc_code="8867-4",
        start=datetime(2026, 5, 1, tzinfo=UTC),
        end=datetime(2026, 7, 1, tzinfo=UTC),
        agg="avg",
    )
    assert len(series) == 2

    snap = await get_today_snapshot(session, user_id=1, as_of=date(2026, 6, 2))
    assert len(snap) == 1
    assert snap[0]["value_num"] == 62.0


# --------------------------------------------------------------------------- #
# Lab dedup uniqueness + trend status filter
# --------------------------------------------------------------------------- #


def _lab_row(*, ingest_key, status="preliminary", value_num=5.4, collected_at=None):
    return {
        "collected_at": collected_at or datetime(2026, 6, 1, tzinfo=UTC),
        "user_id": 1,
        "analyte_code": "4548-4",
        "unit": "%",
        "value_num": value_num,
        "verification_status": status,
        "ingest_key": ingest_key,
    }


async def test_lab_dedup_uniqueness(session):
    from garmindash.repository.labs import upsert_lab_results

    key = "a" * 64
    await upsert_lab_results(session, [_lab_row(ingest_key=key)])
    await upsert_lab_results(session, [_lab_row(ingest_key=key, value_num=6.0)])

    from sqlalchemy import text

    count = await session.execute(
        text("SELECT count(*) FROM lab_results WHERE ingest_key = :k"), {"k": key}
    )
    assert count.scalar_one() == 1


async def test_lab_upsert_does_not_clobber_status(session):
    from garmindash.repository.labs import set_status, upsert_lab_results

    key = "b" * 64
    ids = await upsert_lab_results(session, [_lab_row(ingest_key=key)])
    await set_status(session, ids[0], "final")
    # A re-parse re-ingests as 'preliminary' but must NOT reset the human's 'final'.
    await upsert_lab_results(session, [_lab_row(ingest_key=key, value_num=7.0)])

    from sqlalchemy import text

    status = await session.execute(
        text("SELECT verification_status FROM lab_results WHERE ingest_key = :k"),
        {"k": key},
    )
    assert status.scalar_one() == "final"


async def test_trend_status_filter_excludes_unverified(session):
    from garmindash.repository.labs import get_lab_trend, upsert_lab_results

    await upsert_lab_results(
        session,
        [
            _lab_row(
                ingest_key="f" * 64,
                status="final",
                value_num=5.0,
                collected_at=datetime(2026, 5, 1, tzinfo=UTC),
            ),
            _lab_row(
                ingest_key="p" * 64,
                status="preliminary",
                value_num=9.9,
                collected_at=datetime(2026, 6, 1, tzinfo=UTC),
            ),
            _lab_row(
                ingest_key="e" * 64,
                status="entered-in-error",
                value_num=8.8,
                collected_at=datetime(2026, 6, 2, tzinfo=UTC),
            ),
        ],
    )
    trend = await get_lab_trend(session, user_id=1, analyte_code="4548-4")
    assert [t["value_num"] for t in trend] == [5.0]  # only the 'final' row


async def test_list_labs_status_filter(session):
    from garmindash.repository.labs import list_labs, upsert_lab_results

    await upsert_lab_results(
        session,
        [
            _lab_row(ingest_key="1" * 64, status="final"),
            _lab_row(ingest_key="2" * 64, status="preliminary"),
        ],
    )
    finals = await list_labs(session, user_id=1, status="final")
    assert len(finals) == 1
    assert finals[0]["verification_status"] == "final"


# --------------------------------------------------------------------------- #
# Audit append-only hash chain
# --------------------------------------------------------------------------- #


async def test_audit_append_only_hash_chain(session):
    from garmindash.repository.audit import (
        GENESIS_HASH,
        get_last_hash,
        verify_chain,
        write_audit,
    )

    assert await get_last_hash(session) == GENESIS_HASH

    r1 = await write_audit(session, {"action": "C", "outcome": 0, "provider": "ollama_chat"})
    r2 = await write_audit(
        session, {"action": "R", "outcome": 0, "provider": "anthropic", "is_egress": True}
    )

    # Each row links to its predecessor.
    assert r1["prev_hash"] == GENESIS_HASH
    assert r2["prev_hash"] == r1["row_hash"]
    assert await get_last_hash(session) == r2["row_hash"]

    # Re-read from DB and verify the persisted chain is intact.
    from sqlalchemy import text

    result = await session.execute(
        text(
            "SELECT recorded, type_code, subtype_code, action, outcome, outcome_desc, "
            "agent_who, agent_requestor, agent_network_address, agent_network_type, "
            "source_observer, purpose_of_event, provider, model, is_egress, egress_host, "
            "request_hash, response_hash, input_tokens, output_tokens, cached_tokens, "
            "latency_ms, status, entities, metadata, prev_hash, row_hash "
            "FROM audit_log ORDER BY id ASC"
        )
    )
    rows = []
    for r in result:
        d = dict(r._mapping)
        # recorded comes back as datetime; the writer canonicalized it as ISO string.
        if d.get("recorded") is not None:
            d["recorded"] = d["recorded"].isoformat()
        rows.append(d)
    assert verify_chain(rows) is True
