"""POST /api/labs/upload: parse -> LOINC code -> panel categorize -> mock store.

Uses text uploads (the extractor's PDF tier is import-guarded/integration);
the parse/code/categorize pipeline downstream of extraction is identical.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from garmindash.api import uploads
from garmindash.app import create_app

REPORT_TXT = """\
Laboratory Corporation of America
Date Collected: 06/15/2026

Glucose                   95              mg/dL     70-99
Hemoglobin A1c            5.9      H      %         4.0-5.6
Cholesterol, Total        212      H      mg/dL     100-199
HDL Cholesterol           58              mg/dL     >39
TSH                       2.31            uIU/mL    0.45-4.5
Mystery Analyte XQ-12     7.7             mg/dL     1-10
"""


@pytest.fixture()
def client() -> TestClient:
    uploads.reset_store()
    return TestClient(create_app())


def _upload(client: TestClient, content: bytes = REPORT_TXT.encode(), name: str = "labs.txt"):
    return client.post("/api/labs/upload", files={"file": (name, content, "text/plain")})


def test_upload_parses_codes_and_categorizes(client: TestClient) -> None:
    resp = _upload(client)
    assert resp.status_code == 201, resp.text
    body = resp.json()

    assert body["report"]["parser"] == "deterministic"
    assert body["report"]["lab_name"] == "LabCorp"
    assert body["report"]["report_date"] == "2026-06-15"

    s = body["summary"]
    assert s["analytes_total"] == 5  # Mystery row is unmatched, not guessed
    assert s["coded"] == 5
    assert any("Mystery" in u for u in s["unmatched_lines"])
    # Automatic categorization into clinical panels.
    assert s["panels"]["lipid"] == 2
    assert s["panels"]["cmp"] == 1
    assert s["panels"]["diabetes"] == 1
    assert s["panels"]["thyroid"] == 1

    by_name = {r["analyte_name"]: r for r in body["results"]}
    glucose = by_name["Glucose"]
    assert glucose["analyte_code"] == "2345-7"
    assert glucose["panel"] == "cmp"
    assert glucose["unit"] == "mg/dL"
    assert glucose["interpretation"] == "N"
    assert glucose["collected_at"].startswith("2026-06-15")
    assert glucose["verification_status"] in {"preliminary", "final"}
    # Contract keys: id == ingest_key (stable content hash), text variants null-safe.
    assert glucose["id"] == glucose["ingest_key"]
    assert len(glucose["id"]) == 64
    assert glucose["value_text"] is None
    assert glucose["ref_text"] is None  # clean two-sided range parses numerically
    hdl = by_name["HDL Cholesterol"]
    assert hdl["ref_text"] == ">39"  # one-sided range keeps the verbatim text


def test_uploaded_rows_appear_in_labs_listing(client: TestClient) -> None:
    before = len(client.get("/api/labs").json()["results"])
    _upload(client)
    after = client.get("/api/labs").json()["results"]
    assert len(after) == before + 5
    assert after[0]["source"] == "upload"  # newest first


def test_reupload_is_idempotent(client: TestClient) -> None:
    _upload(client)
    count = len(client.get("/api/labs").json()["results"])
    _upload(client)  # same bytes -> same ingest keys -> deduped
    assert len(client.get("/api/labs").json()["results"]) == count


def test_panel_filter_applies_to_uploads(client: TestClient) -> None:
    _upload(client)
    rows = client.get("/api/labs", params={"panel": "thyroid"}).json()["results"]
    assert rows, "thyroid upload row should be listed"
    assert all(r.get("panel") == "thyroid" for r in rows if r.get("source") == "upload")


def test_unsupported_type_rejected(client: TestClient) -> None:
    resp = client.post("/api/labs/upload", files={"file": ("x.png", b"\x89PNG", "image/png")})
    assert resp.status_code == 415


def test_empty_upload_rejected(client: TestClient) -> None:
    resp = _upload(client, content=b"")
    assert resp.status_code == 400


def test_flag_mismatch_routes_to_review(client: TestClient) -> None:
    # Printed H but value inside the range -> layer-2 mismatch -> needs review.
    resp = _upload(client, content=b"Glucose 80 H mg/dL 70-99\n", name="odd.txt")
    row = resp.json()["results"][0]
    assert row["needs_review"] is True
    assert any("flag_mismatch" in r for r in row["review_reasons"])
    assert row["verification_status"] == "preliminary"


# ------------------------- verify (mock-mode HITL) ------------------------- #


def _first_uploaded(client: TestClient) -> dict:
    rows = client.get("/api/labs").json()["results"]
    return next(r for r in rows if r.get("source") == "upload")


def test_verify_mutates_uploaded_row(client: TestClient) -> None:
    _upload(client)
    row = _first_uploaded(client)
    resp = client.post(f"/api/labs/{row['id']}/verify", json={"status": "final"})
    assert resp.status_code == 200
    # Response reflects the stored row post-mutation (value/unit unchanged here).
    assert resp.json() == {
        "id": row["id"],
        "verification_status": "final",
        "value": row["value"],
        "unit": row["unit"],
    }
    # The mutation is visible on the next listing (the review flow works).
    after = next(r for r in client.get("/api/labs").json()["results"] if r["id"] == row["id"])
    assert after["verification_status"] == "final"


def test_verify_with_correction_amends_uploaded_row(client: TestClient) -> None:
    _upload(client)
    row = _first_uploaded(client)
    resp = client.post(
        f"/api/labs/{row['id']}/verify",
        json={"status": "final", "value": 123.4, "unit": "mg/dL"},
    )
    assert resp.status_code == 200
    body = resp.json()
    # A human edit is never a plain approval: final + correction -> amended.
    assert body["verification_status"] == "amended"
    after = next(r for r in client.get("/api/labs").json()["results"] if r["id"] == row["id"])
    assert after["verification_status"] == "amended"
    assert after["value"] == 123.4
    assert after["unit"] == "mg/dL"


def test_verify_unmatched_id_keeps_echo_for_base_mock_rows(client: TestClient) -> None:
    _upload(client)
    resp = client.post("/api/labs/not-an-uploaded-row/verify", json={"status": "final"})
    assert resp.status_code == 200
    assert resp.json() == {
        "id": "not-an-uploaded-row",
        "verification_status": "final",
        "value": None,
        "unit": None,
    }
    # And it never mutates the upload store.
    assert all(
        r["verification_status"] != "amended"
        for r in client.get("/api/labs").json()["results"]
        if r.get("source") == "upload"
    )
