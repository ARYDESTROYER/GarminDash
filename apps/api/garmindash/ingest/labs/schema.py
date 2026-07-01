"""The single Pydantic v2 model that grammar-constrains Layer-1 LLM extraction.

ONE model, single-sourced (ARCHITECTURE §7.2 / design/labs.md): every provider
schema is generated from :class:`LabReport` via :func:`strict_json_schema`, which
injects ``additionalProperties: false`` and a full ``required`` array on every
object so the response is compatible with Anthropic / OpenAI / Ollama strict
("structured output") modes.

Layer 1 emits **verbatim strings only** — no LOINC, no UCUM canonicalization, no
computed flags. Optionality is modeled with ``null`` unions (strict mode forces
all keys into ``required``). Strict mode does NOT enforce ``minimum``/``maximum``/
``minLength`` etc., so this Pydantic model is the mandatory second-pass validator;
its :func:`AnalyteRow` validator enforces exactly-one-of(value, value_text).

This module has NO heavy imports and is fully unit-testable.
"""

from __future__ import annotations

import copy
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

# HL7 v2 Table 0078 subset the LLM is allowed to COPY (never infer).
FlagLiteral = Literal["H", "L", "HH", "LL", "A", "N"]


class ReferenceRange(BaseModel):
    """A parsed reference interval, verbatim from the report.

    Numeric bounds (``low``/``high``) with inclusivity flags; ``text`` holds the
    original string when the range is one-sided/categorical/conditional and a
    clean numeric parse is not possible. All fields are null-unions so strict
    mode can list every key as required.
    """

    model_config = ConfigDict(extra="forbid")

    low: float | None = None
    high: float | None = None
    low_inclusive: bool = True
    high_inclusive: bool = True
    text: str | None = None


class AnalyteRow(BaseModel):
    """One extracted analyte row (Layer-1 verbatim shape).

    Exactly one of ``value`` (numeric) / ``value_text`` (qualitative, e.g.
    "Negative") must be non-null — enforced by :meth:`_exactly_one_value`.
    ``unit`` and ``flag`` are copied verbatim; canonicalization to UCUM and flag
    reconciliation happen in the deterministic Layer-2 (``parse.normalize_row``).
    """

    model_config = ConfigDict(extra="forbid")

    analyte_name: str
    value: float | None = None
    value_text: str | None = None
    unit: str | None = None
    reference_range: ReferenceRange = ReferenceRange()
    flag: FlagLiteral | None = None
    specimen_date: date | None = None
    page: int | None = None

    @model_validator(mode="after")
    def _exactly_one_value(self) -> AnalyteRow:
        has_num = self.value is not None
        has_text = self.value_text is not None and self.value_text.strip() != ""
        if has_num and has_text:
            raise ValueError(
                "exactly one of value/value_text may be set; both were provided "
                f"for analyte {self.analyte_name!r}"
            )
        if not has_num and not has_text:
            raise ValueError(
                "exactly one of value/value_text must be set; neither was "
                f"provided for analyte {self.analyte_name!r}"
            )
        return self


class LabReport(BaseModel):
    """The wrapper Layer-1 emits: report-level metadata + analyte rows."""

    model_config = ConfigDict(extra="forbid")

    report_date: date | None = None
    lab_name: str | None = None
    analytes: list[AnalyteRow] = []


def _strictify(node: Any) -> Any:
    """Recursively enforce provider strict-mode invariants on a JSON schema.

    On every object node: set ``additionalProperties: false`` and force *all*
    declared properties into ``required`` (strict mode requires this; optionality
    is already modeled as null-unions). ``$defs`` are traversed too.
    """
    if isinstance(node, dict):
        if node.get("type") == "object" and "properties" in node:
            node["additionalProperties"] = False
            node["required"] = list(node["properties"].keys())
        for value in node.values():
            _strictify(value)
    elif isinstance(node, list):
        for item in node:
            _strictify(item)
    return node


def strict_json_schema() -> dict[str, Any]:
    """Return the provider-agnostic strict JSON schema for :class:`LabReport`.

    Single source of the LLM output contract: ``model_json_schema()`` +
    :func:`_strictify`. Copied so the returned dict can be mutated by adapters
    without corrupting Pydantic's cached schema.
    """
    schema = copy.deepcopy(LabReport.model_json_schema())
    return _strictify(schema)
