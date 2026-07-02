"""Smoke test: the mock-backed API returns BUILD_CONTRACT-shaped responses.

Uses FastAPI's TestClient (no DB, no network). Asserts the exact keys the
frontend depends on so a shape regression fails loudly.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from garmindash.app import create_app


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def test_healthz(client: TestClient) -> None:
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_readyz(client: TestClient) -> None:
    resp = client.get("/readyz")
    assert resp.status_code == 200
    assert resp.json()["status"] in {"ready", "unavailable"}


def test_metrics_today_shape(client: TestClient) -> None:
    resp = client.get("/api/metrics/today")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"metrics", "readiness"}
    assert body["metrics"], "expected at least one KPI metric"
    card = body["metrics"][0]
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
    assert isinstance(card["is_official"], bool)
    readiness = body["readiness"]
    assert "score" in readiness
    assert "contributions" in readiness


def test_metrics_timeseries_shape(client: TestClient) -> None:
    resp = client.get("/api/metrics/timeseries", params={"loinc": "8867-4"})
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {"loinc", "unit", "points"}
    assert body["loinc"] == "8867-4"
    assert body["points"], "expected non-empty timeseries for a known LOINC"
    epoch_ms, value = body["points"][0]
    assert isinstance(epoch_ms, int)
    assert isinstance(value, (int, float))


def test_labs_shape(client: TestClient) -> None:
    resp = client.get("/api/labs")
    assert resp.status_code == 200
    body = resp.json()
    assert "results" in body
    assert body["results"], "expected at least one lab result"
    row = body["results"][0]
    assert set(row.keys()) == {
        "id",
        "analyte_code",
        "display",
        "value",
        "value_text",
        "unit",
        "ref_low",
        "ref_high",
        "ref_text",
        "interpretation",
        "collected_at",
        "verification_status",
        "confidence",
        "panel",
    }
    assert isinstance(row["id"], str) and row["id"]
    # ids are stable: the same mock row keeps the same id across requests
    again = client.get("/api/labs").json()["results"][0]
    assert again["id"] == row["id"]


def test_labs_panel_is_real_slug_and_filters(client: TestClient) -> None:
    from garmindash.ingest.labs.panels import PANEL_LABELS

    rows = client.get("/api/labs").json()["results"]
    assert all(r["panel"] in PANEL_LABELS for r in rows)
    lipid = client.get("/api/labs", params={"panel": "lipid"}).json()["results"]
    assert lipid, "expected lipid-panel mock rows"
    assert all(r["panel"] == "lipid" for r in lipid)


def test_labs_verify(client: TestClient) -> None:
    resp = client.post("/api/labs/abc123/verify", json={"status": "final"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["verification_status"] == "final"
    assert body["id"] == "abc123"


def test_settings_consent_shape(client: TestClient) -> None:
    resp = client.get("/api/settings/consent")
    assert resp.status_code == 200
    body = resp.json()
    assert isinstance(body, list)
    assert body
    entry = body[0]
    assert set(entry.keys()) == {"provider", "opted_in"}
    # Cloud providers default to opted_out (fail-closed egress).
    providers = {e["provider"]: e["opted_in"] for e in body}
    assert providers.get("anthropic") is False
    assert providers.get("openai") is False


def test_settings_egress_shape(client: TestClient) -> None:
    resp = client.get("/api/settings/egress")
    assert resp.status_code == 200
    body = resp.json()
    assert "events" in body
    assert body["events"]
    event = body["events"][0]
    assert set(event.keys()) == {
        "at",
        "provider",
        "model",
        "host",
        "input_tokens",
        "output_tokens",
    }


def test_chat_sse_stream(client: TestClient) -> None:
    resp = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "how am I doing?"}]},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    text = resp.text
    assert "event: token" in text
    assert "event: done" in text


def test_sync_status_shape(client: TestClient) -> None:
    resp = client.get("/api/sync/status")
    assert resp.status_code == 200
    body = resp.json()
    assert set(body.keys()) == {
        "source",
        "watermark_date",
        "last_sync_at",
        "last_sync_status",
        "circuit_open",
        "backoff_until",
    }
