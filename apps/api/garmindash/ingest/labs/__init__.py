"""Lab-PDF ingestion pipeline (ARCHITECTURE §7, design/labs.md).

Linear, deterministic-first: tiered extract -> two-layer LLM parse -> LOINC map
-> deterministic normalize -> FHIR bundle -> dedup -> HITL verify.

Pure, unit-testable logic (the deterministic normalize layer, the LOINC
override map, the confidence/routing/status lifecycle, and the vendor/column
classifier) lives in modules that import NO heavy dependencies at module top.
pdfplumber / camelot / OCR / vision / rapidfuzz / the LLM gateway are all
import-guarded inside functions so ``tests/unit`` never pulls them at collection.
"""

from __future__ import annotations

from garmindash.ingest.labs.schema import AnalyteRow, LabReport, ReferenceRange

__all__ = ["AnalyteRow", "LabReport", "ReferenceRange"]
