"""Deterministic (no-LLM) lab-report line parser — the offline upload tier.

The upload endpoint must work on a fresh install with no Ollama and no cloud
opt-in, so this module parses extracted report text with the same curated
analyte synonyms the LOINC resolver uses (:mod:`~garmindash.ingest.labs.loinc_map`)
plus the vetted unit lexicon from :mod:`~garmindash.ingest.labs.parse`. It is
PURE (regex/string only, no heavy imports) and fully unit-testable.

Grammar per line (LabCorp / Quest / generic LIS text layouts all reduce to it):

    <known analyte synonym> <value|qualitative> [flag] [unit] [reference range]

Only rows whose analyte name matches a known synonym are emitted — an unknown
name cannot be LOINC-coded or categorized anyway, so it is surfaced in
``unmatched`` for the human review queue instead of being guessed at. The LLM
tier (``run_pipeline``) remains the escalation path for layouts this parser
cannot read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime

import structlog

from garmindash.ingest.labs.loinc_map import _OVERRIDES, _norm
from garmindash.ingest.labs.parse import _UCUM_LOOKUP, parse_reference_range
from garmindash.ingest.labs.schema import AnalyteRow, LabReport

log = structlog.get_logger(__name__)

# Longest raw-token prefix that can still be one analyte name.
_MAX_NAME_TOKENS = 8

_NUM_RE = re.compile(r"[-+]?\d+(?:[.,]\d+)?")
_RANGE_RE = re.compile(
    r"(?:(?:<=|>=|<|>|≤|≥)\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*[-–—]\s*\d+(?:\.\d+)?)"
)
_FLAG_TOKENS = frozenset({"H", "L", "HH", "LL", "A"})
_QUALITATIVE_RE = re.compile(
    r"\b(negative|positive|not\s+detected|detected|reactive|non-?reactive|trace|normal|abnormal)\b",
    re.I,
)

# Labeled collection-date extraction. Never falls back to "any date on the page"
# — an unlabeled date is as likely to be the patient's DOB or the print date.
_DATE_LABEL_RE = re.compile(
    r"(?:date\s+)?(?:collected|collection|specimen\s+(?:date|collected)|drawn)"
    r"[^0-9]{0,10}(\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4})",
    re.I,
)
# Separators pre-normalized to "/"; US month-first tried before day-first
# (LabCorp/Quest are US), ISO year-first is unambiguous.
_DATE_FORMATS = ("%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%d/%m/%Y")


def _parse_labeled_date(text: str) -> date | None:
    """Find a labeled collection date (PURE). Returns None rather than guessing."""
    m = _DATE_LABEL_RE.search(text)
    if m is None:
        return None
    raw = m.group(1).replace(".", "/").replace("-", "/")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def _match_name_prefix(raw_tokens: list[str]) -> int:
    """Number of leading raw tokens that normalize to a known analyte synonym.

    Tries the LONGEST prefix first so "Hemoglobin A1c" beats "Hemoglobin", and
    matches on the *normalized* prefix so "HDL-C" (one raw token, two normalized
    words) still hits the "hdl c" synonym. Returns 0 when nothing matches.
    """
    upper = min(_MAX_NAME_TOKENS, len(raw_tokens))
    for k in range(upper, 0, -1):
        if _norm(" ".join(raw_tokens[:k])) in _OVERRIDES:
            return k
    return 0


def _find_unit(tokens: list[str]) -> str | None:
    """First whitespace token that canonicalizes to a vetted UCUM unit."""
    for tok in tokens:
        key = re.sub(r"\s+", "", tok.strip().lower())
        if key and key in _UCUM_LOOKUP:
            return tok
    return None


def _find_flag(tokens: list[str]) -> str | None:
    """First token that IS exactly a flag letter (token-exact: 'mmol/L' != 'L')."""
    for tok in tokens:
        if tok in _FLAG_TOKENS:
            return tok
    return None


@dataclass
class FallbackParse:
    """Outcome of the deterministic parse: the report + coverage accounting."""

    report: LabReport
    lines_total: int = 0
    lines_matched: int = 0
    unmatched: list[str] = field(default_factory=list)


def _parse_line(raw_line: str) -> AnalyteRow | None:
    """Parse one text line into a verbatim :class:`AnalyteRow`, or None."""
    raw_tokens = raw_line.split()
    if not raw_tokens:
        return None
    n_words = _match_name_prefix(raw_tokens)
    if n_words == 0:
        return None

    # Work on the RAW remainder so units/flags keep their case.
    rest_tokens = raw_tokens[n_words:]
    rest = " ".join(rest_tokens)

    value: float | None = None
    value_text: str | None = None
    m_num = _NUM_RE.search(rest)
    m_qual = _QUALITATIVE_RE.search(rest)
    if m_num is not None and (m_qual is None or m_num.start() < m_qual.start()):
        value = float(m_num.group(0).replace(",", "."))
        rest_after_value = rest[m_num.end() :]
    elif m_qual is not None:
        value_text = m_qual.group(0)
        rest_after_value = rest[m_qual.end() :]
    else:
        return None  # a row with no result is a header/comment, not an analyte

    after_tokens = rest_after_value.split()
    unit = _find_unit(after_tokens)
    flag = _find_flag(after_tokens)

    ref_m = _RANGE_RE.search(rest_after_value)
    ref = parse_reference_range(ref_m.group(0)) if ref_m else parse_reference_range(None)

    return AnalyteRow(
        analyte_name=" ".join(raw_tokens[:n_words]),
        value=value,
        value_text=value_text,
        unit=unit,
        reference_range=ref,
        flag=flag,  # verbatim printed flag; Layer-2 recomputes + reconciles
    )


def _looks_like_analyte_row(raw_line: str) -> bool:
    """Heuristic for 'this was probably a result row we failed to recognize'."""
    tokens = raw_line.split()
    return bool(_NUM_RE.search(raw_line)) and _find_unit(tokens) is not None


def parse_deterministic(text: str) -> FallbackParse:
    """Parse extracted report text without any LLM (PURE).

    Emits only rows whose analyte name is a known synonym (they are the only
    ones that can be LOINC-coded and categorized); result-looking lines that
    match no synonym are collected in ``unmatched`` for the review UI. The
    report date comes only from an explicitly labeled collection date.
    """
    lines = [ln.strip() for ln in text.splitlines()]
    rows: list[AnalyteRow] = []
    unmatched: list[str] = []
    total = 0
    for raw_line in lines:
        if not raw_line:
            continue
        total += 1
        try:
            row = _parse_line(raw_line)
        except ValueError:  # AnalyteRow validator (e.g. both value kinds) — skip
            log.debug("labs_fallback_row_invalid", line=raw_line[:80])
            row = None
        if row is not None:
            rows.append(row)
        elif _looks_like_analyte_row(raw_line):
            unmatched.append(raw_line[:80])

    report = LabReport(
        report_date=_parse_labeled_date(text),
        lab_name=None,
        analytes=rows,
    )
    log.info(
        "labs_fallback_parsed",
        lines=total,
        matched=len(rows),
        unmatched=len(unmatched),
    )
    return FallbackParse(
        report=report,
        lines_total=total,
        lines_matched=len(rows),
        unmatched=unmatched,
    )


__all__ = ["FallbackParse", "parse_deterministic"]
