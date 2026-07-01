"""End-to-end Garmin GDPR-import -> repository upsert (requires docker/TimescaleDB).

Marked ``@pytest.mark.integration`` and skipped locally without docker. Builds a
GDPR export ZIP in-memory from the JSON fixtures, runs the pure importer to get
NormalizedPoints, then upserts them through the shared repository layer against a
real Postgres and asserts the coded rows landed (and that a re-import is a no-op).

Heavy deps (testcontainers/asyncpg) come from the package ``conftest`` fixtures,
which import them lazily; this module itself imports only stdlib + the pure
importer at collection time.
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

_FIX = Path(__file__).resolve().parents[1] / "fixtures" / "garmin"


def _fixture_bytes(name: str) -> bytes:
    return (_FIX / name).read_bytes()


def _build_gdpr_zip() -> bytes:
    """Assemble a realistic nested GDPR export ZIP from the JSON fixtures.

    Places files under distinct ``DI-Connect-*`` dirs (the importer must iterate
    all of them, dispatching on filename suffix/prefix), plus one unknown-suffix
    file that must be logged-and-skipped rather than dropped silently.
    """
    # sleepData files are lists of nightly records; wrap the single fixture.
    sleep_dto = json.loads(_fixture_bytes("sleep.json"))["dailySleepDTO"]
    sleep_records = json.dumps([sleep_dto]).encode()

    uds_records = b"[" + _fixture_bytes("user_summary.json") + b"]"
    maxmet_records = _fixture_bytes("max_metrics.json")
    biometrics_records = _fixture_bytes("biometrics.json")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "DI_CONNECT/DI-Connect-Wellness/2026_2026_123_sleepData.json", sleep_records
        )
        zf.writestr("DI_CONNECT/DI-Connect-Aggregator/UDSFile_20260701.json", uds_records)
        zf.writestr(
            "DI_CONNECT/DI-Connect-Metrics/MetricsMaxMetData_20260701.json", maxmet_records
        )
        zf.writestr(
            "DI_CONNECT/DI-Connect-Wellness/x_userBioMetrics.json", biometrics_records
        )
        # unknown suffix — must be skipped, not error out.
        zf.writestr("DI_CONNECT/DI-Connect-User/user_profile.json", b'{"tz":"UTC"}')
    return buf.getvalue()


async def _fetch_value(session, *, loinc_code, effective_date, user_id=1):
    from sqlalchemy import text

    result = await session.execute(
        text(
            "SELECT value_num, source FROM observation "
            "WHERE loinc_code = :c AND effective_date = :d AND user_id = :u"
        ),
        {"c": loinc_code, "d": effective_date, "u": user_id},
    )
    return result.one_or_none()


async def test_gdpr_import_to_repository_upsert(session, raw_ingestion_id):
    """Import a GDPR ZIP, upsert the points, and assert coded rows landed."""
    from garmindash.ingest.garmin.gdpr_import import import_zip
    from garmindash.repository.observations import upsert_points

    points = import_zip(_build_gdpr_zip())
    assert points, "importer produced no points from the fixture ZIP"
    # Every point is a canonical, source-tagged NormalizedPoint before upsert.
    assert all(p.source == "gdpr_export" for p in points)

    written = await upsert_points(
        session, points, user_id=1, raw_ingestion_id=raw_ingestion_id
    )
    assert written > 0

    # Sleep total (LOINC 93832-4, seconds) landed under its wake-date bucket.
    row = await _fetch_value(
        session, loinc_code="93832-4", effective_date=date(2026, 7, 1)
    )
    assert row is not None
    assert row.value_num == 27000.0
    assert row.source == "gdpr_export"

    # VO2max (LOINC 60842-2) from the max-metrics file landed too.
    vo2 = await _fetch_value(
        session, loinc_code="60842-2", effective_date=date(2026, 7, 1)
    )
    assert vo2 is not None
    assert vo2.value_num == pytest.approx(48.3)

    # Body weight from biometrics: grams (74600) converted to kg at the boundary.
    weight = await _fetch_value(
        session, loinc_code="29463-7", effective_date=date(2026, 7, 1)
    )
    assert weight is not None
    assert weight.value_num == pytest.approx(74.6)


async def test_gdpr_reimport_is_idempotent(session, raw_ingestion_id):
    """Re-importing the same ZIP must be a no-op (unique key + priority guard)."""
    from sqlalchemy import text

    from garmindash.ingest.garmin.gdpr_import import import_zip
    from garmindash.repository.observations import upsert_points

    zip_bytes = _build_gdpr_zip()
    points = import_zip(zip_bytes)

    await upsert_points(session, points, user_id=1, raw_ingestion_id=raw_ingestion_id)
    count_1 = await session.execute(text("SELECT count(*) FROM observation"))
    n1 = count_1.scalar_one()

    # Second identical import: same deterministic keys -> no new rows.
    await upsert_points(
        session, import_zip(zip_bytes), user_id=1, raw_ingestion_id=raw_ingestion_id
    )
    count_2 = await session.execute(text("SELECT count(*) FROM observation"))
    assert count_2.scalar_one() == n1
