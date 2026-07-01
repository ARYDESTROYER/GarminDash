"""Tiered PDF extractor + PURE vendor/column classifier (ARCHITECTURE §7.1).

The tiered extractor (pdfplumber native-vs-scanned gate, Camelot lattice tables,
pdfplumber text-strategy fallback, local OCR, opt-in frontier vision) is
import-guarded: every heavy dependency is imported *inside* the function that
needs it, with a clear "requires the 'labs' extra" error. Nothing here is
imported at module top, so ``tests/unit`` can import this module freely.

The vendor detector and column-profile selector are PURE regex/string logic and
are unit-tested against sample extracted text. The Quest branch is the safety-
critical one: abnormality is encoded by value placement in the "OUT OF RANGE"
column, not an H/L letter, so a LabCorp flag-letter parser would mark every Quest
abnormal as normal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

import structlog

log = structlog.get_logger(__name__)


class Vendor(str, Enum):
    """Detected lab vendor -> selects a column profile."""

    LABCORP = "labcorp"
    QUEST = "quest"
    LIS = "lis"  # generic hospital LIS (Epic Beaker / Cerner / Sunquest / Meditech)
    UNKNOWN = "unknown"

    def __str__(self) -> str:  # pragma: no cover - convenience
        return self.value


# --- Vendor header/footer signatures (case-insensitive) ---------------------
_LABCORP_PATTERNS = (
    re.compile(r"laboratory\s+corporation\s+of\s+america", re.I),
    re.compile(r"\blabcorp\b", re.I),
)
_QUEST_PATTERNS = (
    re.compile(r"quest\s+diagnostics", re.I),
    re.compile(r"questdiagnostics\.com", re.I),
)
# Generic hospital LIS markers (only consulted if not LabCorp/Quest).
_LIS_PATTERNS = (
    re.compile(r"\bepic\b|\bbeaker\b", re.I),
    re.compile(r"\bcerner\b|\bpowerchart\b", re.I),
    re.compile(r"\bsunquest\b", re.I),
    re.compile(r"\bmeditech\b", re.I),
    re.compile(r"\bcollected\b.*\bstatus\b", re.I),
)

# The distinguishing Quest signal: an explicit "OUT OF RANGE" value column.
_OUT_OF_RANGE_RE = re.compile(r"out\s*of\s*range", re.I)
_IN_RANGE_RE = re.compile(r"\bin\s*range\b", re.I)


def detect_vendor(text: str) -> Vendor:
    """Classify the lab vendor from extracted report text (PURE).

    LabCorp / Quest are matched by header/footer brand strings first; a generic
    hospital LIS is matched only if neither brand appears. The Quest
    "OUT OF RANGE" column heading is treated as a strong Quest signal even absent
    the brand string (some Quest PDFs put the brand only in a page footer image).
    """
    if not text:
        return Vendor.UNKNOWN
    if any(p.search(text) for p in _LABCORP_PATTERNS):
        return Vendor.LABCORP
    if any(p.search(text) for p in _QUEST_PATTERNS):
        return Vendor.QUEST
    # Quest column layout without an explicit brand string.
    if _OUT_OF_RANGE_RE.search(text) and _IN_RANGE_RE.search(text):
        return Vendor.QUEST
    if any(p.search(text) for p in _LIS_PATTERNS):
        return Vendor.LIS
    return Vendor.UNKNOWN


@dataclass(frozen=True)
class ColumnProfile:
    """How a vendor encodes result columns and abnormality.

    ``flag_in_column`` True  -> a dedicated FLAG column carries H/L letters
                        (LabCorp / most LIS).
    ``flag_by_placement`` True -> abnormality is encoded by which value column the
                        result sits in (Quest "OUT OF RANGE") — there is NO H/L
                        letter, so a flag-letter parser must NOT be used.
    ``header_keywords`` are matched against detected column headers (never fixed
    positional indices).
    """

    vendor: Vendor
    header_keywords: tuple[str, ...]
    flag_in_column: bool
    flag_by_placement: bool
    out_of_range_header: str | None = None
    aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)


_LABCORP_PROFILE = ColumnProfile(
    vendor=Vendor.LABCORP,
    header_keywords=("test", "result", "flag", "units", "reference interval", "lab"),
    flag_in_column=True,
    flag_by_placement=False,
    aliases={
        "analyte": ("test", "test name", "analyte"),
        "value": ("result",),
        "flag": ("flag",),
        "unit": ("units", "unit"),
        "reference": ("reference interval", "reference range"),
    },
)

_QUEST_PROFILE = ColumnProfile(
    vendor=Vendor.QUEST,
    header_keywords=("test", "in range", "out of range", "reference range", "lab"),
    flag_in_column=False,
    flag_by_placement=True,
    out_of_range_header="out of range",
    aliases={
        "analyte": ("test", "analyte", "test name"),
        "in_range": ("in range",),
        "out_of_range": ("out of range",),
        "reference": ("reference range", "reference interval"),
        "unit": ("units", "unit"),
    },
)

_LIS_PROFILE = ColumnProfile(
    vendor=Vendor.LIS,
    header_keywords=("component", "value", "ref range", "flag", "status"),
    flag_in_column=True,
    flag_by_placement=False,
    aliases={
        "analyte": ("component", "test", "analyte"),
        "value": ("value", "result"),
        "flag": ("flag",),
        "unit": ("units", "unit"),
        "reference": ("ref range", "reference range", "reference interval"),
    },
)

_UNKNOWN_PROFILE = ColumnProfile(
    vendor=Vendor.UNKNOWN,
    header_keywords=("test", "result", "units", "reference"),
    flag_in_column=True,
    flag_by_placement=False,
    aliases={
        "analyte": ("test", "component", "analyte"),
        "value": ("result", "value"),
        "flag": ("flag",),
        "unit": ("units", "unit"),
        "reference": ("reference range", "reference interval", "ref range"),
    },
)

_PROFILES: dict[Vendor, ColumnProfile] = {
    Vendor.LABCORP: _LABCORP_PROFILE,
    Vendor.QUEST: _QUEST_PROFILE,
    Vendor.LIS: _LIS_PROFILE,
    Vendor.UNKNOWN: _UNKNOWN_PROFILE,
}


def column_profile(vendor: Vendor) -> ColumnProfile:
    """Return the column profile for a detected vendor (PURE)."""
    return _PROFILES[vendor]


def select_profile(text: str) -> ColumnProfile:
    """Convenience: detect vendor from text and return its column profile (PURE)."""
    return column_profile(detect_vendor(text))


def map_headers(headers: list[str], profile: ColumnProfile) -> dict[str, int]:
    """Map logical column roles -> header indices by keyword (NEVER fixed indices).

    Matches each profile alias against the (lowercased, whitespace-collapsed)
    header cells. Returns ``{role: index}`` for every role whose alias is found.
    This is what lets the Quest branch locate the "OUT OF RANGE" value column by
    heading rather than assuming a position.
    """
    norm = [re.sub(r"\s+", " ", (h or "").strip().lower()) for h in headers]
    mapping: dict[str, int] = {}
    for role, aliases in profile.aliases.items():
        for idx, cell in enumerate(norm):
            if any(alias in cell for alias in aliases):
                mapping[role] = idx
                break
    return mapping


# --------------------------------------------------------------------------- #
# Tiered extractor — every heavy dependency imported INSIDE the function.
# --------------------------------------------------------------------------- #

_LABS_EXTRA_HINT = (
    "requires the 'labs' extra (pdfplumber/camelot-py); install with "
    "`pip install garmindash[labs]`"
)


@dataclass
class ExtractResult:
    """Output of the tiered extractor for one PDF."""

    text: str
    page_count: int
    vendor: Vendor
    tool: str  # provenance: which tier produced the text
    pages_scanned: int = 0


def _require(module: str):
    """Import a heavy extractor dependency, raising a clear extra hint."""
    import importlib

    try:
        return importlib.import_module(module)
    except ImportError as exc:  # pragma: no cover - exercised in integration
        raise RuntimeError(f"{module} {_LABS_EXTRA_HINT}") from exc


def page_is_scanned(page) -> bool:  # pragma: no cover - integration (needs pdfplumber)
    """Stage-0 native-vs-scanned gate: a page with no ``chars`` is scanned."""
    return not getattr(page, "chars", None)


def extract_text_pdfplumber(pdf_path: str) -> ExtractResult:  # pragma: no cover - integration
    """Stage-0/2 fallback: layout-preserving text extraction via pdfplumber.

    Import-guarded. Returns concatenated ``extract_text(layout=True)`` output
    plus vendor detection and a scanned-page count for the router.
    """
    pdfplumber = _require("pdfplumber")
    parts: list[str] = []
    scanned = 0
    with pdfplumber.open(pdf_path) as pdf:  # type: ignore[attr-defined]
        page_count = len(pdf.pages)
        for page in pdf.pages:
            if page_is_scanned(page):
                scanned += 1
                continue
            parts.append(page.extract_text(layout=True) or "")
    text = "\n".join(parts)
    return ExtractResult(
        text=text,
        page_count=page_count,
        vendor=detect_vendor(text),
        tool="pdfplumber",
        pages_scanned=scanned,
    )


def extract_tables_camelot(pdf_path: str, pages: str = "all") -> list:  # pragma: no cover
    """Stage-1: Camelot 2.0 (pdfium) lattice tables. Import-guarded.

    Uses the tuned lattice settings from the design (``line_scale=40``,
    ``process_background=True``, ``copy_text=['h','v']``, ``split_text=True``);
    on low ``parsing_report`` accuracy the caller should retry ``flavor='network'``.
    """
    camelot = _require("camelot")
    return camelot.read_pdf(  # type: ignore[attr-defined]
        pdf_path,
        pages=pages,
        flavor="lattice",
        process_background=True,
        copy_text=["h", "v"],
        split_text=True,
        line_scale=40,
    )


def extract(pdf_path: str) -> ExtractResult:  # pragma: no cover - integration
    """Run the tiered extractor for a PDF and return combined text + provenance.

    Deterministic-first: native text via pdfplumber; OCR / frontier vision tiers
    are separate opt-in escalations (not run here) and remain behind the egress
    gate. This entrypoint is import-guarded and only exercised under integration.
    """
    log.info("labs_extract_start", pdf_path=pdf_path)
    result = extract_text_pdfplumber(pdf_path)
    log.info(
        "labs_extract_done",
        pdf_path=pdf_path,
        vendor=result.vendor.value,
        pages=result.page_count,
        pages_scanned=result.pages_scanned,
    )
    return result
