"""Unit tests for POST /api/metrics/manual + the mock-mode manual store merge.

Mock mode (USE_MOCK_DATA=true default): entries land in the in-process store and
must surface in GET /api/metrics/timeseries and GET /api/metrics/today. The
validation layer rejects unknown metric_keys, non-canonical units, and value
types that contradict the metric's FHIR value type — all as 422.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from garmindash.api import manual_store
from garmindash.app import create_app


@pytest.fixture(autouse=True)
def _clean_store() -> None:
    manual_store.reset_store()
    yield
    manual_store.reset_store()


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


# --------------------------------------------------------------------------- create
def test_manual_entry_quantity_created(client: TestClient) -> None:
    resp = client.post(
        "/api/metrics/manual",
        json={
            "metric_key": "garmin.body_temperature",
            "value": 36.8,
            "unit": "Cel",
            "effective_time": _now_iso(),
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["metric_key"] == "garmin.body_temperature"
    assert body["loinc"] == "8310-5"
    assert body["value"] == 36.8
    assert body["unit"] == "Cel"
    assert body["source"] == "manual"
    assert body["persisted"] == "memory"  # mock mode: in-process store


def test_manual_entry_unit_optional_defaults_canonical(client: TestClient) -> None:
    resp = client.post(
        "/api/metrics/manual",
        json={"metric_key": "garmin.blood_pressure_systolic", "value": 118},
    )
    assert resp.status_code == 201
    assert resp.json()["unit"] == "mm[Hg]"


def test_manual_entry_categorical_string_value(client: TestClient) -> None:
    resp = client.post(
        "/api/metrics/manual",
        json={"metric_key": "garmin.menstrual_phase", "value": "Luteal"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["value"] == "luteal"  # canonical lower-case token
    assert body["unit"] is None  # categorical metrics carry no unit


# --------------------------------------------------------------------------- validation
def test_manual_entry_unknown_metric_key_422(client: TestClient) -> None:
    resp = client.post("/api/metrics/manual", json={"metric_key": "garmin.nope", "value": 1})
    assert resp.status_code == 422
    assert "coverage matrix" in resp.json()["detail"]


def test_manual_entry_wrong_unit_422(client: TestClient) -> None:
    resp = client.post(
        "/api/metrics/manual",
        json={"metric_key": "garmin.body_temperature", "value": 98.2, "unit": "degF"},
    )
    assert resp.status_code == 422
    assert "Cel" in resp.json()["detail"]


def test_manual_entry_non_numeric_value_for_quantity_422(client: TestClient) -> None:
    resp = client.post(
        "/api/metrics/manual",
        json={"metric_key": "garmin.body_temperature", "value": "feverish"},
    )
    assert resp.status_code == 422
    assert "numeric" in resp.json()["detail"]


def test_manual_entry_numeric_value_for_categorical_422(client: TestClient) -> None:
    resp = client.post(
        "/api/metrics/manual",
        json={"metric_key": "garmin.menstrual_phase", "value": 3},
    )
    assert resp.status_code == 422
    assert "categorical" in resp.json()["detail"]


def test_manual_entry_missing_fields_422(client: TestClient) -> None:
    resp = client.post("/api/metrics/manual", json={"metric_key": "garmin.steps"})
    assert resp.status_code == 422  # pydantic shape validation


# --------------------------------------------------------------------------- mock merge
def test_manual_point_merges_into_timeseries(client: TestClient) -> None:
    # blood pressure has NO mock generator: without the manual point the mock
    # series is empty, so the merged point is unambiguously ours.
    before = client.get("/api/metrics/timeseries", params={"loinc": "8480-6"}).json()
    assert before["points"] == []

    created = client.post(
        "/api/metrics/manual",
        json={"metric_key": "garmin.blood_pressure_systolic", "value": 118},
    )
    assert created.status_code == 201

    after = client.get("/api/metrics/timeseries", params={"loinc": "8480-6"}).json()
    assert len(after["points"]) == 1
    epoch_ms, value = after["points"][0]
    assert value == 118.0
    assert isinstance(epoch_ms, int)


def test_manual_points_sorted_into_existing_series(client: TestClient) -> None:
    resp = client.post(
        "/api/metrics/manual",
        json={"metric_key": "garmin.resting_heart_rate", "value": 49},
    )
    assert resp.status_code == 201
    series = client.get("/api/metrics/timeseries", params={"loinc": "40443-4"}).json()
    epochs = [p[0] for p in series["points"]]
    assert epochs == sorted(epochs)  # merged and re-sorted
    assert any(p[1] == 49.0 for p in series["points"])


def test_manual_point_overrides_today_card(client: TestClient) -> None:
    base = client.get("/api/metrics/today").json()
    rhr_before = next(c for c in base["metrics"] if c["metric_key"] == "garmin.resting_heart_rate")
    assert rhr_before["value"] != 49.0

    client.post(
        "/api/metrics/manual",
        json={"metric_key": "garmin.resting_heart_rate", "value": 49},
    )
    merged = client.get("/api/metrics/today").json()
    rhr = next(c for c in merged["metrics"] if c["metric_key"] == "garmin.resting_heart_rate")
    assert rhr["value"] == 49.0  # manual (highest precedence) replaces the mock value


def test_manual_point_appends_new_today_card_with_contract_shape(client: TestClient) -> None:
    client.post(
        "/api/metrics/manual",
        json={"metric_key": "garmin.blood_pressure_systolic", "value": 118},
    )
    merged = client.get("/api/metrics/today").json()
    card = next(c for c in merged["metrics"] if c["metric_key"] == "garmin.blood_pressure_systolic")
    assert set(card.keys()) == {
        "metric_key",
        "loinc",
        "display",
        "value",
        "unit",
        "as_of",
        "delta_7d",
        "is_official",
    }
    assert card["loinc"] == "8480-6"
    assert card["value"] == 118.0
    assert card["is_official"] is True


def test_latest_manual_point_wins_on_today_card(client: TestClient) -> None:
    early = datetime.now(UTC).replace(hour=6, minute=0)
    late = datetime.now(UTC).replace(hour=9, minute=0)
    for value, at in ((36.5, early), (37.1, late)):
        client.post(
            "/api/metrics/manual",
            json={
                "metric_key": "garmin.body_temperature",
                "value": value,
                "effective_time": at.isoformat(),
            },
        )
    merged = client.get("/api/metrics/today").json()
    card = next(c for c in merged["metrics"] if c["metric_key"] == "garmin.body_temperature")
    assert card["value"] == 37.1
