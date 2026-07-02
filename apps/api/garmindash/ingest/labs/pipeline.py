"""Lab-PDF pipeline orchestration (ARCHITECTURE §7).

extract -> parse (Layer 1 LLM verbatim) -> LOINC map -> normalize (Layer 2,
deterministic) -> FHIR Observation bundle -> dedup key -> HITL confidence/route.

The heavy pieces (PDF extraction, the LLM gateway) are import-guarded: extraction
runs only when a ``pdf_path`` is given, and Layer-1 uses an injectable
``llm_call`` so integration tests can drive the full pipeline with a stub LLM and
no network. The pure per-row work (:func:`process_report`) has no heavy imports
and turns a parsed :class:`LabReport` into :class:`ProcessedRow` records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime

import structlog

from garmindash.coverage.matrix import MATRIX
from garmindash.fhir import codesystems as CS
from garmindash.fhir.observation import build_observation
from garmindash.ingest.labs.loinc_map import LoincMatch, resolve_override
from garmindash.ingest.labs.parse import NormalizedRow, normalize_row
from garmindash.ingest.labs.schema import AnalyteRow, LabReport
from garmindash.ingest.labs.verify import (
    ConfidenceResult,
    ReviewBucket,
    Status,
    gd_confidence,
    initial_status,
    route,
)
from garmindash.normalize.interpretation import to_fhir_interpretation
from garmindash.repository.idempotency import lab_ingest_key

log = structlog.get_logger(__name__)

_DEDUP_IDENTIFIER_SYSTEM = "urn:garmindash:lab-observation"


@dataclass
class ProcessedRow:
    """One fully-processed analyte row: normalized + coded + scored + FHIR + key."""

    normalized: NormalizedRow
    loinc: LoincMatch | None
    confidence: ConfidenceResult
    status: Status
    ingest_key: str
    observation: dict | None
    effective_time: datetime


def _effective_time(specimen_date, report_date: date | None) -> datetime:
    """Trend axis = specimen collection date (never report/issued date).

    Falls back to the report date when the specimen date is missing (marked
    upstream); truncated to date precision at UTC midnight for date-only labs.
    """
    d = specimen_date or report_date
    if isinstance(d, datetime):
        return d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)
    if isinstance(d, date):
        return datetime(d.year, d.month, d.day, tzinfo=UTC)
    return datetime.now(UTC)


def dedup_key(
    *,
    patient_id: str,
    loinc_code: str,
    code_system: str,
    effective: datetime,
    value: float | None,
    value_text: str | None,
    unit: str | None,
    specimen: str | None = None,
) -> str:
    """Pipeline-shaped adapter over the ONE canonical lab ingest key (PURE).

    INVARIANT: there is exactly one ingest-key implementation in the codebase —
    :func:`garmindash.repository.idempotency.lab_ingest_key` (SHA-256 over RFC
    8785/JCS canonical JSON, effective time truncated to an ISO date). This
    function only adapts the pipeline's argument shape and MUST NOT hash
    anything itself, so the pipeline, the repository upsert, and the mock upload
    store always agree on the same key for the same row (pinned by
    ``test_idempotency``). Numeric ``value`` wins; qualitative rows fold
    ``value_text`` into the ``value`` slot (JCS keeps ``5.4`` and ``"5.4"``
    distinct). Returns the hex digest stored in ``lab_results.ingest_key`` and
    ``Observation.identifier``.
    """
    return lab_ingest_key(
        patient_id=patient_id,
        code_system=code_system,
        code=loinc_code,
        effective=effective,
        value=value if value is not None else value_text,
        unit=unit,
        specimen=specimen,
    )


def _range_plausible(row: NormalizedRow) -> bool:
    """Soft signal: numeric value present and (if a range exists) not absurd.

    Qualitative rows (value_text) pass. A numeric value with no range passes
    (cannot disprove); with a range, values wildly outside (>10x the span beyond
    a bound) are treated as implausible OCR/parse artifacts.
    """
    if row.value is None:
        return row.value_text is not None
    rr = row.reference_range
    if rr.low is None and rr.high is None:
        return True
    span = None
    if rr.low is not None and rr.high is not None:
        span = rr.high - rr.low
    if span and span > 0:
        if rr.low is not None and row.value < rr.low - 10 * span:
            return False
        if rr.high is not None and row.value > rr.high + 10 * span:
            return False
    return True


def process_row(
    row: AnalyteRow,
    *,
    report_date: date | None,
    patient_id: str,
    model_self_conf: float = 0.9,
    ocr_clean: float = 1.0,
) -> ProcessedRow:
    """Process one verbatim row into a fully-coded, scored :class:`ProcessedRow` (PURE).

    Runs Layer-2 normalize, override-only LOINC resolution, the multi-signal
    confidence blend + routing, the FHIR Observation build, and the dedup key.
    LOINC resolution uses the offline override map only (the embedding/NLM tiers
    are egress-gated and injected by the pipeline caller when allowed).
    """
    norm = normalize_row(row)
    loinc = resolve_override(row.analyte_name)

    signals: dict[str, float | bool] = {
        "model_self": model_self_conf,
        "loinc_match": loinc is not None,
        "ucum_valid": norm.ucum_unit is not None or norm.value is None,
        "range_plausible": _range_plausible(norm),
        "ocr_clean": ocr_clean if not norm.needs_review else min(ocr_clean, 0.6),
        "multi_pass_agreement": not norm.needs_review,
    }
    conf = route(signals)
    status = initial_status(conf.bucket)

    eff = _effective_time(norm.specimen_date, report_date)

    observation: dict | None = None
    ingest_key = ""
    if loinc is not None:
        defn = MATRIX[loinc.metric_key]
        interp = to_fhir_interpretation(norm.flag)
        observation = build_observation(
            defn,
            value=norm.value,
            value_text=norm.value_text,
            effective_time=eff,
            effective_date=eff.date(),
            subject_id=patient_id,
            interpretation=interp,
            reference_low=norm.reference_range.low,
            reference_high=norm.reference_range.high,
        )
        observation["status"] = status.value
        ingest_key = dedup_key(
            patient_id=patient_id,
            loinc_code=loinc.loinc_code,
            code_system=loinc.code_system,
            effective=eff,
            value=norm.value,
            value_text=norm.value_text,
            unit=norm.ucum_unit,
        )
        observation.setdefault("identifier", []).append(
            {"system": _DEDUP_IDENTIFIER_SYSTEM, "value": ingest_key}
        )

    return ProcessedRow(
        normalized=norm,
        loinc=loinc,
        confidence=conf,
        status=status,
        ingest_key=ingest_key,
        observation=observation,
        effective_time=eff,
    )


@dataclass
class ProcessedReport:
    """All processed rows for one parsed :class:`LabReport`, deduped by ingest_key."""

    rows: list[ProcessedRow] = field(default_factory=list)
    report_date: date | None = None
    lab_name: str | None = None

    @property
    def observations(self) -> list[dict]:
        return [r.observation for r in self.rows if r.observation is not None]


def process_report(report: LabReport, *, patient_id: str) -> ProcessedReport:
    """Process a parsed :class:`LabReport` into deduped :class:`ProcessedRow`s (PURE).

    Later rows sharing an ``ingest_key`` with an earlier row are dropped
    (idempotency mirror of the Postgres ``ON CONFLICT (ingest_key, collected_at)``
    guard).
    """
    seen: set[str] = set()
    out: list[ProcessedRow] = []
    for row in report.analytes:
        pr = process_row(row, report_date=report.report_date, patient_id=patient_id)
        if pr.ingest_key and pr.ingest_key in seen:
            log.info("labs_dedup_skip", analyte=row.analyte_name, ingest_key=pr.ingest_key)
            continue
        if pr.ingest_key:
            seen.add(pr.ingest_key)
        out.append(pr)
    return ProcessedReport(rows=out, report_date=report.report_date, lab_name=report.lab_name)


def run_pipeline(
    text: str,
    *,
    patient_id: str,
    model: str = "local-default",
    llm_call=None,
) -> ProcessedReport:  # pragma: no cover - integration (LLM/extract tier)
    """Full pipeline from extracted text: Layer-1 LLM parse -> process_report.

    Import-guarded: :func:`~garmindash.ingest.labs.parse.extract_verbatim` lazily
    pulls the LLM gateway unless an ``llm_call`` stub is injected (integration
    tests do exactly this to drive the whole pipeline without heavy imports).
    """
    from garmindash.ingest.labs.parse import extract_verbatim

    report = extract_verbatim(text, model=model, llm_call=llm_call)
    return process_report(report, patient_id=patient_id)


__all__ = [
    "ProcessedReport",
    "ProcessedRow",
    "dedup_key",
    "gd_confidence",
    "process_report",
    "process_row",
    "run_pipeline",
    "CS",
    "ReviewBucket",
]
