"""Labs endpoints: analyte listing, PDF/report upload, HITL verify transition.

Shapes pinned by BUILD_CONTRACT. Upload runs the full ingest pipeline
(extract -> parse -> LOINC code -> panel categorize -> confidence route) and
persists to ``lab_results`` when a DB is wired, or to the in-process upload
store in mock mode so the review flow works with zero infrastructure. Verify
maps to an ``Observation.status`` transition (final|amended|entered-in-error).
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel

from garmindash import mockdata
from garmindash.api import uploads
from garmindash.api.deps import Session, get_db, require_session
from garmindash.api.transform import labs_response
from garmindash.config import get_settings
from garmindash.repository import labs as labs_repo

router = APIRouter(prefix="/api/labs", tags=["labs"])

VerifyStatus = Literal["final", "amended", "entered-in-error"]

# Single-user self-hosted app: a synchronous parse of a lab PDF is a few
# seconds; cap the payload well above any real report.
_MAX_UPLOAD_BYTES = 25 * 1024 * 1024
_PDF_CONTENT_TYPES = {"application/pdf", "application/x-pdf"}
_TEXT_CONTENT_TYPES = {"text/plain"}


class VerifyRequest(BaseModel):
    """Body for ``POST /api/labs/{id}/verify``."""

    status: VerifyStatus
    value: float | None = None
    unit: str | None = None


def _labs_service(panel: str | None, status_f: str | None) -> dict[str, object]:
    """Mock listing = deterministic mock draws + anything uploaded this process."""
    base = mockdata.lab_results(panel=panel, status=status_f)
    uploaded = uploads.stored_results(panel=panel, status=status_f)
    if uploaded:
        base["results"] = uploaded + list(base["results"])  # newest (uploads) first
    return base


def _effective_status(req: VerifyRequest) -> str:
    """Apply amended semantics: an approval that edits value/unit is 'amended'.

    Mirrors the §7.5 lifecycle — ``final -> amended`` is the edit transition, so
    a human correction can never masquerade as a plain approval.
    """
    if req.status == "final" and (req.value is not None or req.unit is not None):
        return "amended"
    return req.status


def _verify_echo(result_id: str, status_value: str, req: VerifyRequest) -> dict[str, object]:
    """Echo response for base mock rows (deterministic generator, nothing to mutate)."""
    return {
        "id": result_id,
        "verification_status": status_value,
        "value": req.value,
        "unit": req.unit,
    }


@router.get("")
async def list_labs(
    session: Annotated[Session, Depends(require_session)],
    panel: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    db: Annotated[Any, Depends(get_db)] = None,
) -> dict[str, object]:
    """`{ results: [{ analyte_code, display, value, unit, ... }] }`."""
    if not get_settings().use_mock_data and db is not None:
        rows = await labs_repo.list_labs(db, user_id=session.user_id, panel=panel, status=status)
        return labs_response(rows)
    return _labs_service(panel, status)


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_lab_report(
    session: Annotated[Session, Depends(require_session)],
    file: Annotated[UploadFile, File(description="Lab report: PDF (or plain text)")],
    db: Annotated[Any, Depends(get_db)] = None,
) -> dict[str, object]:
    """Ingest one lab report: parse, LOINC-code, categorize into panels, store.

    Returns the processed report + per-analyte rows (panel, confidence,
    verification status, review reasons) for the review UI. Rows that route
    ``auto-final`` are immediately trend-safe; everything else lands in the
    review queue as ``preliminary``.
    """
    filename = file.filename or "report"
    content_type = (file.content_type or "").lower()
    is_pdf = content_type in _PDF_CONTENT_TYPES or filename.lower().endswith(".pdf")
    is_text = content_type in _TEXT_CONTENT_TYPES or filename.lower().endswith(".txt")
    if not is_pdf and not is_text:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"unsupported file type {content_type or filename!r}; upload a PDF",
        )

    data = await file.read()
    if len(data) > _MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"file exceeds {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit",
        )
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="empty upload")

    try:
        outcome = uploads.process_upload(
            data,
            filename=filename,
            is_pdf=is_pdf,
            patient_id=str(session.user_id),
            user_id=session.user_id,
        )
    except RuntimeError as exc:  # import-guarded extractor: labs extra missing
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    if not get_settings().use_mock_data and db is not None:
        report = outcome.response["report"]
        report_id = await labs_repo.upsert_report(
            db,
            user_id=session.user_id,
            source_pdf_hash=outcome.pdf_hash,
            lab_name=report.get("lab_name"),
            vendor=report.get("vendor"),
            report_date=outcome.processed.report_date,
            page_count=report.get("page_count"),
        )
        for row in outcome.row_dicts:
            row["source_report_id"] = report_id
        await labs_repo.upsert_lab_results(db, outcome.row_dicts)
        await db.commit()
        outcome.response["report"]["id"] = report_id
    else:
        uploads.store_mock_results(outcome)

    return outcome.response


@router.post("/{result_id}/verify")
async def verify_lab(
    result_id: str,
    req: VerifyRequest,
    _session: Annotated[Session, Depends(require_session)],
    db: Annotated[Any, Depends(get_db)] = None,
) -> dict[str, object]:
    """Transition a lab result's verification status (HITL, §7.5).

    A corrected ``value``/``unit`` sent with ``status="final"`` is recorded as
    ``amended``. DB mode updates the ``lab_results`` row by numeric id and
    commits (404 when nothing matches). Mock mode mutates the uploaded row in
    the in-process store when ``result_id`` matches one (so the review flow
    visibly works), and keeps echo semantics for base mock rows.
    """
    effective = _effective_status(req)

    if not get_settings().use_mock_data and db is not None:
        try:
            lab_id = int(result_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"unknown lab result id {result_id!r}",
            ) from exc
        updated = await labs_repo.set_status(
            db, lab_id, effective, value_num=req.value, unit=req.unit
        )
        if not updated:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"unknown lab result id {result_id!r}",
            )
        await db.commit()
        return {
            "id": result_id,
            "verification_status": effective,
            "value": req.value,
            "unit": req.unit,
        }

    stored = uploads.verify_stored(result_id, status=effective, value=req.value, unit=req.unit)
    if stored is not None:
        return {
            "id": result_id,
            "verification_status": stored["verification_status"],
            "value": stored["value"],
            "unit": stored["unit"],
        }
    return _verify_echo(result_id, effective, req)
