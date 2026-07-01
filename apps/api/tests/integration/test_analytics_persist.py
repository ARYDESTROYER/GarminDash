"""Integration: persist derived-analytics outputs into ``derived_metrics``.

The analytics modules are pure compute, but the nightly job that consumes them
writes their results to the ``derived_metrics`` mirror table (ARCHITECTURE.md
§4.11) keyed by ``(effective_date, user_id, metric_key)``. These tests exercise
that compute -> store -> read-back path against a real TimescaleDB container,
proving the derived-metric rows round-trip with their contribution ``inputs``
JSON intact and that recomputes overwrite by primary key (idempotent nightly run).

Marked ``integration`` and skipped when docker/testcontainers are unavailable.
All heavy imports are lazy (inside the tests) so collection stays pure.
"""

from __future__ import annotations

import datetime as dt

import pytest

from garmindash.analytics import hrv, readiness, sleep, training_load
from garmindash.coverage.metric_key import MetricKey

pytestmark = pytest.mark.integration

_USER = 1


async def _upsert_derived(session, *, day: dt.date, metric_key: str, value, inputs):
    """INSERT ... ON CONFLICT upsert into derived_metrics (nightly-job semantics)."""
    from sqlalchemy import text

    await session.execute(
        text(
            "INSERT INTO derived_metrics "
            "(effective_date, user_id, metric_key, value_num, inputs) "
            "VALUES (:d, :u, :k, :v, CAST(:i AS jsonb)) "
            "ON CONFLICT (effective_date, user_id, metric_key) "
            "DO UPDATE SET value_num = EXCLUDED.value_num, "
            "inputs = EXCLUDED.inputs, computed_at = now()"
        ),
        {"d": day, "u": _USER, "k": metric_key, "v": value, "i": inputs},
    )


async def _read_derived(session, *, day: dt.date, metric_key: str):
    from sqlalchemy import text

    row = await session.execute(
        text(
            "SELECT value_num, inputs FROM derived_metrics "
            "WHERE effective_date = :d AND user_id = :u AND metric_key = :k"
        ),
        {"d": day, "u": _USER, "k": metric_key},
    )
    return row.one_or_none()


@pytest.mark.asyncio
async def test_readiness_derived_metric_roundtrips(session) -> None:
    import json

    res = readiness.compute_readiness(
        ln_rmssd_today=4.4,
        ln_rmssd_baseline_mean=4.0,
        ln_rmssd_baseline_sd=0.2,
        rhr_today=49,
        rhr_baseline_mean=55,
        rhr_baseline_sd=3,
        n_baseline_days=30,
    )
    assert res.ready and res.score is not None

    day = dt.date(2026, 7, 1)
    await _upsert_derived(
        session,
        day=day,
        metric_key=MetricKey.DERIVED_READINESS.value,
        value=res.score,
        inputs=json.dumps(res.contributions),
    )

    got = await _read_derived(session, day=day, metric_key=MetricKey.DERIVED_READINESS.value)
    assert got is not None
    value_num, inputs = got
    assert value_num == pytest.approx(res.score)
    assert set(inputs.keys()) == {"hrv", "rhr"}


@pytest.mark.asyncio
async def test_acwr_derived_metric_roundtrips(session) -> None:
    import json

    loads = [10.0] * 60
    acwr = training_load.compute_acwr(loads)
    assert acwr.ready and acwr.ratio_ewma is not None

    day = dt.date(2026, 7, 1)
    await _upsert_derived(
        session,
        day=day,
        metric_key=MetricKey.DERIVED_ACWR_EWMA.value,
        value=acwr.ratio_ewma,
        inputs=json.dumps({"acute": acwr.acute_ewma, "chronic": acwr.chronic_ewma}),
    )

    got = await _read_derived(session, day=day, metric_key=MetricKey.DERIVED_ACWR_EWMA.value)
    assert got is not None
    value_num, _inputs = got
    assert value_num == pytest.approx(1.0, rel=1e-6)


@pytest.mark.asyncio
async def test_sri_derived_metric_roundtrips(session) -> None:
    import json

    third = sleep.EPOCHS_PER_DAY // 3
    day_vec = [1] * third + [0] * (sleep.EPOCHS_PER_DAY - third)
    days = [list(day_vec) for _ in range(10)]
    res = sleep.sleep_regularity_index(days)
    assert res.ready and res.sri is not None

    day = dt.date(2026, 7, 1)
    await _upsert_derived(
        session,
        day=day,
        metric_key=MetricKey.DERIVED_SLEEP_REGULARITY.value,
        value=res.sri,
        inputs=json.dumps({"n_day_pairs": res.n_day_pairs, "n_days": res.n_days}),
    )

    got = await _read_derived(
        session, day=day, metric_key=MetricKey.DERIVED_SLEEP_REGULARITY.value
    )
    assert got is not None
    value_num, inputs = got
    assert value_num == pytest.approx(100.0)
    assert inputs["n_days"] == 10


@pytest.mark.asyncio
async def test_nightly_recompute_is_idempotent_by_pk(session) -> None:
    """A second nightly run for the same day overwrites (does not duplicate)."""
    import json

    from sqlalchemy import text

    day = dt.date(2026, 7, 1)
    key = MetricKey.DERIVED_TRAINING_LOAD_EWMA.value

    first = training_load.ewma([5.0] * 40, training_load.LAMBDA_ACUTE)
    await _upsert_derived(session, day=day, metric_key=key, value=first, inputs=json.dumps({}))

    # Recompute with more data -> new value, same PK.
    second = training_load.ewma([5.0] * 39 + [50.0], training_load.LAMBDA_ACUTE)
    await _upsert_derived(session, day=day, metric_key=key, value=second, inputs=json.dumps({}))

    count = await session.execute(
        text(
            "SELECT count(*) FROM derived_metrics "
            "WHERE effective_date = :d AND user_id = :u AND metric_key = :k"
        ),
        {"d": day, "u": _USER, "k": key},
    )
    assert count.scalar_one() == 1

    got = await _read_derived(session, day=day, metric_key=key)
    assert got is not None
    assert got[0] == pytest.approx(second)
    assert second != first


@pytest.mark.asyncio
async def test_hrv_baseline_feeds_readiness_derived(session) -> None:
    """End-to-end: HRV baseline -> readiness composite -> persisted derived row."""
    import json

    ln_series = [4.0 + 0.1 * ((i % 5) - 2) for i in range(30)]
    baseline = hrv.compute_baseline(ln_series)
    assert baseline.ready

    res = readiness.compute_readiness(
        ln_rmssd_today=ln_series[-1],
        ln_rmssd_baseline_mean=baseline.baseline_mean_ln,
        ln_rmssd_baseline_sd=baseline.baseline_sd_ln,
        rhr_today=54,
        rhr_baseline_mean=55,
        rhr_baseline_sd=3,
        n_baseline_days=baseline.n_baseline,
    )
    assert res.ready and res.score is not None

    day = dt.date(2026, 7, 2)
    await _upsert_derived(
        session,
        day=day,
        metric_key=MetricKey.DERIVED_READINESS.value,
        value=res.score,
        inputs=json.dumps(res.contributions),
    )
    got = await _read_derived(session, day=day, metric_key=MetricKey.DERIVED_READINESS.value)
    assert got is not None
    assert 0.0 <= got[0] <= 100.0
