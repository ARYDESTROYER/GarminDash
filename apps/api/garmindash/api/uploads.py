"""Lab-report upload orchestration: bytes -> extract -> parse -> code -> categorize.

Owns the flow behind ``POST /api/labs/upload``:

1. content-hash + save the raw file under ``settings.upload_dir`` (provenance);
2. extract text (tiered PDF extractor for PDFs; UTF-8 decode for ``.txt``);
3. parse — deterministic tier first (:mod:`~garmindash.ingest.labs.fallback`,
   zero-LLM so uploads work on a fresh install), escalating to the Layer-1 LLM
   parse only when the deterministic tier finds nothing and a gateway is
   reachable;
4. process rows (:func:`~garmindash.ingest.labs.pipeline.process_report`):
   UCUM normalize, LOINC code, confidence route, FHIR build, dedup key;
5. categorize each coded row into a clinical panel
   (:mod:`~garmindash.ingest.labs.panels`).

Persistence is mode-split: with a DB session the rows land in ``lab_results``
(idempotent on ``ingest_key``) plus a ``reports`` provenance row; in mock mode
(no DB) results go to an in-process store that ``GET /api/labs`` merges in, so
the full upload -> categorized-review flow works with zero infrastructure.
"""

from __future__ import annotations

import hashlib
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog

from garmindash.config import get_settings
from garmindash.ingest.labs.extract import Vendor, detect_vendor
from garmindash.ingest.labs.fallback import parse_deterministic
from garmindash.ingest.labs.panels import panel_for
from garmindash.ingest.labs.pipeline import ProcessedReport, ProcessedRow, process_report
from garmindash.ingest.labs.schema import LabReport

log = structlog.get_logger(__name__)

_VENDOR_DISPLAY: dict[Vendor, str] = {
    Vendor.LABCORP: "LabCorp",
    Vendor.QUEST: "Quest Diagnostics",
    Vendor.LIS: "Hospital LIS",
}


# --------------------------------------------------------------------------- #
# Mock-mode in-process store (module-level; single-user, single-process app).
# --------------------------------------------------------------------------- #
_UPLOADED_RESULTS: list[dict[str, Any]] = []
_UPLOADED_KEYS: set[str] = set()


def reset_store() -> None:
    """Clear the mock-mode upload store (tests)."""
    _UPLOADED_RESULTS.clear()
    _UPLOADED_KEYS.clear()


def stored_results(panel: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    """Uploaded rows (mock mode), newest first, with optional panel/status filters."""
    rows = list(reversed(_UPLOADED_RESULTS))
    if panel:
        rows = [r for r in rows if r.get("panel") == panel]
    if status:
        rows = [r for r in rows if r.get("verification_status") == status]
    return rows


def _store(rows: list[dict[str, Any]]) -> None:
    """Add rows to the mock store, deduped on ingest_key (mirror of Postgres)."""
    for row in rows:
        key = row.get("ingest_key")
        if key and key in _UPLOADED_KEYS:
            continue
        if key:
            _UPLOADED_KEYS.add(key)
        _UPLOADED_RESULTS.append(row)


def verify_stored(
    result_id: str,
    *,
    status: str,
    value: float | None = None,
    unit: str | None = None,
) -> dict[str, Any] | None:
    """Transition an uploaded row's verification status in the mock store (HITL).

    Rows are addressed by ``id`` (== ``ingest_key``). Mutates the stored row in
    place — a corrected ``value`` / ``unit`` is applied too — so the review flow
    is visible on the next ``GET /api/labs``. Returns the mutated row, or None
    when no uploaded row matches (base mock rows are not stored here; the router
    falls back to echo semantics for those).
    """
    for row in _UPLOADED_RESULTS:
        if result_id in (row.get("id"), row.get("ingest_key")):
            row["verification_status"] = status
            if value is not None:
                row["value"] = value
            if unit is not None:
                row["unit"] = unit
            return row
    return None


# --------------------------------------------------------------------------- #
# Filesystem provenance.
# --------------------------------------------------------------------------- #
def _resolve_upload_dir() -> Path:
    """Writable upload dir: ``settings.upload_dir`` or a tempdir fallback (dev).

    The configured default (``/data/uploads``) exists in the container; on a dev
    laptop it is usually not writable, so fall back to a stable tempdir rather
    than failing the upload — provenance still lands on disk either way.
    """
    configured = get_settings().upload_dir
    try:
        configured.mkdir(parents=True, exist_ok=True)
        return configured
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "garmindash-uploads"
        fallback.mkdir(parents=True, exist_ok=True)
        log.warning("upload_dir_fallback", configured=str(configured), fallback=str(fallback))
        return fallback


def save_upload(data: bytes, *, suffix: str) -> tuple[Path, str]:
    """Persist raw upload bytes under a content-hash name; returns (path, sha256)."""
    sha = hashlib.sha256(data).hexdigest()
    path = _resolve_upload_dir() / f"{sha}{suffix}"
    if not path.exists():  # same bytes -> same file; re-upload is a no-op
        path.write_bytes(data)
    return path, sha


# --------------------------------------------------------------------------- #
# The pipeline run.
# --------------------------------------------------------------------------- #
@dataclass
class UploadOutcome:
    """Everything the router needs: response payload + rows for persistence."""

    response: dict[str, Any]
    processed: ProcessedReport
    pdf_hash: str
    row_dicts: list[dict[str, Any]] = field(default_factory=list)


def _extract_text(path: Path, data: bytes, *, is_pdf: bool) -> tuple[str, Vendor, int, int]:
    """(text, vendor, page_count, pages_scanned) for a saved upload."""
    if is_pdf:
        from garmindash.ingest.labs.extract import extract  # import-guarded tier

        result = extract(str(path))
        return result.text, result.vendor, result.page_count, result.pages_scanned
    text = data.decode("utf-8", errors="replace")
    return text, detect_vendor(text), 1, 0


def _response_row(pr: ProcessedRow) -> dict[str, Any]:
    """Shape one ProcessedRow like a GET /api/labs row + review/categorization info.

    ``id`` is the row's ``ingest_key`` (stable content hash — the same string a
    re-upload produces), so the verify endpoint can address uploaded rows in the
    mock store. Uncoded rows have no key and thus a null ``id`` (they are never
    stored or verifiable anyway).
    """
    n = pr.normalized
    coded = pr.loinc is not None
    value: Any = n.value if n.value is not None else n.value_text
    return {
        "id": pr.ingest_key or None,
        "analyte_code": pr.loinc.loinc_code if coded else None,
        "display": pr.loinc.display if coded else n.analyte_name,
        "analyte_name": n.analyte_name,
        "value": value,
        "value_text": n.value_text,
        "unit": n.ucum_unit or n.raw_unit or "",
        "ref_low": n.reference_range.low,
        "ref_high": n.reference_range.high,
        "ref_text": n.reference_range.text,
        "interpretation": n.flag,
        "collected_at": pr.effective_time.isoformat(),
        "verification_status": pr.status.value,
        "confidence": round(pr.confidence.gd_confidence, 3),
        "panel": panel_for(pr.loinc.metric_key) if coded else None,
        "needs_review": n.needs_review or not coded,
        "review_reasons": list(n.review_reasons) + ([] if coded else ["no_loinc_match"]),
        "ingest_key": pr.ingest_key or None,
        "source": "upload",
    }


def _repository_row(pr: ProcessedRow, *, user_id: int, report_id: int | None) -> dict[str, Any]:
    """Shape one coded ProcessedRow for ``repository.labs.upsert_lab_results``."""
    n = pr.normalized
    assert pr.loinc is not None  # caller filters to coded rows
    return {
        "collected_at": pr.effective_time,
        "user_id": user_id,
        "analyte_code": pr.loinc.loinc_code,
        "analyte_system": pr.loinc.code_system,
        "value_num": n.value,
        "value_text": n.value_text,
        "unit": n.ucum_unit,
        "reference_low": n.reference_range.low,
        "reference_high": n.reference_range.high,
        "reference_text": n.reference_range.text,
        "interpretation_flag": n.flag,
        "specimen": panel_for(pr.loinc.metric_key),
        "verification_status": pr.status.value,
        "gd_confidence": round(pr.confidence.gd_confidence, 3),
        "gd_confidence_signals": {k: float(v) for k, v in pr.confidence.signals.items()},
        "source_report_id": report_id,
        "ingest_key": pr.ingest_key,
    }


def _try_llm_parse(text: str) -> LabReport | None:
    """Escalate to the Layer-1 LLM parse; None on any failure (offline is normal)."""
    try:
        from garmindash.ingest.labs.parse import extract_verbatim

        return extract_verbatim(text, model=get_settings().llm_default_alias)
    except Exception as exc:  # noqa: BLE001 - no gateway/Ollama is an expected state
        log.info("labs_upload_llm_unavailable", error=str(exc)[:200])
        return None


def process_upload(
    data: bytes,
    *,
    filename: str,
    is_pdf: bool,
    patient_id: str,
    user_id: int,
) -> UploadOutcome:
    """Run the full upload pipeline on raw bytes (no I/O beyond file save/extract).

    Raises ``RuntimeError`` (from the import-guarded extractor) when PDF support
    is not installed — the router maps that to a 503 with the install hint.
    """
    suffix = ".pdf" if is_pdf else ".txt"
    path, sha = save_upload(data, suffix=suffix)
    text, vendor, page_count, pages_scanned = _extract_text(path, data, is_pdf=is_pdf)

    fb = parse_deterministic(text)
    report, parser, llm_note = fb.report, "deterministic", None
    if not report.analytes:
        llm_report = _try_llm_parse(text)
        if llm_report is not None and llm_report.analytes:
            report, parser = llm_report, "llm"
        elif llm_report is None:
            llm_note = "llm gateway unreachable; deterministic result kept"

    if report.lab_name is None and vendor in _VENDOR_DISPLAY:
        report = report.model_copy(update={"lab_name": _VENDOR_DISPLAY[vendor]})

    processed = process_report(report, patient_id=patient_id)
    rows = [_response_row(pr) for pr in processed.rows]

    coded = [r for r in rows if r["analyte_code"]]
    panels: dict[str, int] = {}
    for r in coded:
        if r["panel"]:
            panels[r["panel"]] = panels.get(r["panel"], 0) + 1

    response: dict[str, Any] = {
        "report": {
            "filename": filename,
            "pdf_hash": sha,
            "lab_name": processed.lab_name,
            "vendor": vendor.value,
            "report_date": processed.report_date.isoformat() if processed.report_date else None,
            "page_count": page_count,
            "pages_scanned": pages_scanned,
            "parser": parser,
            "uploaded_at": datetime.now(UTC).isoformat(),
        },
        "summary": {
            "analytes_total": len(rows),
            "coded": len(coded),
            "uncoded": len(rows) - len(coded),
            "needs_review": sum(1 for r in rows if r["needs_review"]),
            "auto_final": sum(1 for r in rows if r["verification_status"] == "final"),
            "panels": panels,
            "unmatched_lines": fb.unmatched[:20],
        },
        "results": rows,
    }
    if llm_note:
        response["report"]["note"] = llm_note

    row_dicts = [
        _repository_row(pr, user_id=user_id, report_id=None)
        for pr in processed.rows
        if pr.loinc is not None
    ]
    log.info(
        "labs_upload_processed",
        filename=filename,
        parser=parser,
        analytes=len(rows),
        coded=len(coded),
        panels=panels,
    )
    return UploadOutcome(response=response, processed=processed, pdf_hash=sha, row_dicts=row_dicts)


def store_mock_results(outcome: UploadOutcome) -> None:
    """Mock mode: make uploaded rows visible to GET /api/labs immediately."""
    _store([r for r in outcome.response["results"] if r["analyte_code"]])


__all__ = [
    "UploadOutcome",
    "process_upload",
    "reset_store",
    "save_upload",
    "store_mock_results",
    "stored_results",
    "verify_stored",
]
