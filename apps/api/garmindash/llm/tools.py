"""Canonical tool type, provider adapters, and the read-only SQL guard.

PURE, import-clean module (ARCHITECTURE.md §8.3, design/llm.md).

* One canonical :class:`Tool` type ``{name, description, parameters(JSON Schema)}``.
  Store JSON Schema ONCE; adapt per provider:
    - :func:`to_openai`  -> nests under ``function`` (OpenAI Chat / local models).
    - :func:`to_anthropic` -> renames ``parameters`` -> ``input_schema``.
* :func:`normalize_tool_call` normalizes a provider tool-call into the canonical
  ``{id, name, args}`` shape (OpenAI/local ``arguments`` is a JSON *string* to be
  parsed in a try/except; Anthropic ``input`` is already an object).
* :func:`validate_readonly_sql` — a PURE fallback validator (single statement,
  starts with SELECT, no DDL/DML) that also injects ``LIMIT``. The authoritative
  ``pglast`` AST parse is import-guarded (:func:`parse_readonly_sql`) and falls
  back to the pure validator when ``pglast`` is unavailable.
* Narrow DB tools (``get_metric_timeseries``, ``get_latest_labs``,
  ``get_daily_metrics``) are declared as :class:`Tool` specs.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

# --- Canonical tool type -------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Tool:
    """Provider-agnostic tool definition. JSON Schema stored ONCE in ``parameters``."""

    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=dict)


def to_openai(tool: Tool) -> dict[str, Any]:
    """Adapt a :class:`Tool` to the OpenAI Chat / local (Ollama, vLLM) shape.

    Nests the spec under ``function`` with ``type='function'``. Local models are
    routed through this adapter unchanged.
    """
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        },
    }


def to_anthropic(tool: Tool) -> dict[str, Any]:
    """Adapt a :class:`Tool` to the Anthropic shape (``parameters`` -> ``input_schema``)."""
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": tool.parameters,
    }


@dataclass(frozen=True, slots=True)
class NormalizedToolCall:
    """Canonical normalized tool call: ``{id, name, args}``."""

    id: str
    name: str
    args: dict[str, Any]


def _coerce_args(raw: Any) -> dict[str, Any]:
    """Coerce provider ``arguments``/``input`` into an object.

    OpenAI/local encode arguments as a JSON *string* (parse in try/except);
    Anthropic passes an object directly. Malformed/empty payloads -> ``{}``.
    """
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def normalize_tool_call(resp: Any) -> NormalizedToolCall:
    """Normalize a single provider tool-call into ``{id, name, args}``.

    Accepts either a plain dict (already-parsed provider payload) or an object
    with attribute access (e.g. a LiteLLM/OpenAI ``ChatCompletionMessageToolCall``
    or an Anthropic ``ToolUseBlock``). Handles both shapes:

    * OpenAI/local: ``{"id", "function": {"name", "arguments": <json string>}}``.
    * Anthropic: ``{"id"|"tool_use_id", "name", "input": <object>}``.

    On a streamed tool turn, reassemble chunks via
    ``litellm.stream_chunk_builder(chunks, messages=messages)`` BEFORE calling
    this — never parse ``delta.tool_calls`` fragments incrementally.
    """
    getter = _make_getter(resp)

    call_id = getter("id") or getter("tool_use_id") or ""
    fn = getter("function")

    if fn is not None:
        fn_get = _make_getter(fn)
        name = fn_get("name") or ""
        args = _coerce_args(fn_get("arguments"))
    else:
        name = getter("name") or ""
        # Anthropic uses ``input``; be lenient and accept ``arguments`` too.
        raw_args = getter("input")
        if raw_args is None:
            raw_args = getter("arguments")
        args = _coerce_args(raw_args)

    return NormalizedToolCall(id=str(call_id), name=str(name), args=args)


def _make_getter(obj: Any):
    """Return a ``key -> value | None`` accessor for dicts or attr-objects."""
    if isinstance(obj, dict):
        return lambda k: obj.get(k)
    return lambda k: getattr(obj, k, None)


# --- Read-only SQL guard -------------------------------------------------------

DEFAULT_ROW_LIMIT = 1000

# Keywords that must never appear as a statement — DDL/DML/side-effecting.
_FORBIDDEN_KEYWORDS = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "TRUNCATE",
        "ALTER",
        "CREATE",
        "GRANT",
        "REVOKE",
        "MERGE",
        "CALL",
        "EXECUTE",
        "COPY",
        "VACUUM",
        "ANALYZE",
        "REINDEX",
        "REFRESH",
        "COMMENT",
        "LOCK",
        "SET",
        "RESET",
        "PREPARE",
        "DEALLOCATE",
        "LISTEN",
        "NOTIFY",
        "DO",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "SAVEPOINT",
        "INTO",  # SELECT ... INTO creates a table.
    }
)

_LINE_COMMENT = re.compile(r"--[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# A single dollar-quoted body is fine, but stacked statements are not; we detect
# a semicolon that separates two non-empty statements.
_LIMIT_TAIL = re.compile(r"\blimit\b\s+\d+\s*(offset\s+\d+\s*)?$", re.IGNORECASE)


class SqlGuardError(ValueError):
    """Raised when a candidate SQL string fails the read-only guard."""


def _strip_comments(sql: str) -> str:
    sql = _BLOCK_COMMENT.sub(" ", sql)
    sql = _LINE_COMMENT.sub(" ", sql)
    return sql


def _split_statements(sql: str) -> list[str]:
    """Split on unquoted, non-dollar-quoted semicolons; return non-empty parts."""
    parts: list[str] = []
    buf: list[str] = []
    i = 0
    n = len(sql)
    quote: str | None = None  # active ' or " quote char
    dollar_tag: str | None = None
    while i < n:
        ch = sql[i]
        if dollar_tag is not None:
            if sql.startswith(dollar_tag, i):
                buf.append(dollar_tag)
                i += len(dollar_tag)
                dollar_tag = None
                continue
            buf.append(ch)
            i += 1
            continue
        if quote is not None:
            buf.append(ch)
            if ch == quote:
                # doubled quote = escaped literal quote
                if i + 1 < n and sql[i + 1] == quote:
                    buf.append(sql[i + 1])
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == "$":
            m = re.match(r"\$[A-Za-z0-9_]*\$", sql[i:])
            if m:
                dollar_tag = m.group(0)
                buf.append(dollar_tag)
                i += len(dollar_tag)
                continue
        if ch == ";":
            parts.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def validate_readonly_sql(sql: str, *, row_limit: int = DEFAULT_ROW_LIMIT) -> str:
    """PURE fallback validator + ``LIMIT`` injector for a single SELECT.

    Guarantees (server-side, never prompt-enforced):
      * exactly one statement (rejects stacked-injection ``;`` payloads),
      * the statement starts with ``SELECT`` (or a leading ``WITH ... SELECT`` CTE),
      * no DDL/DML/side-effecting keyword appears anywhere,
      * a ``LIMIT`` is present (injected as ``LIMIT row_limit`` if missing).

    Args:
        sql: Candidate SQL from the model's ``run_readonly_sql`` tool call.
        row_limit: Row cap injected when no ``LIMIT`` is present.

    Returns:
        The validated SQL with a guaranteed ``LIMIT`` clause.

    Raises:
        SqlGuardError: If the statement is not a safe single ``SELECT``.
    """
    if not sql or not sql.strip():
        raise SqlGuardError("empty SQL")

    cleaned = _strip_comments(sql)
    statements = _split_statements(cleaned)
    if len(statements) != 1:
        raise SqlGuardError(
            f"expected exactly one statement, found {len(statements)} (stacked SQL rejected)"
        )
    stmt = statements[0]

    words = [w.upper() for w in _WORD.findall(stmt)]
    if not words:
        raise SqlGuardError("no SQL tokens found")

    first = words[0]
    if first not in ("SELECT", "WITH"):
        raise SqlGuardError(f"only SELECT queries are allowed (got {first})")

    # A WITH ... CTE must still resolve to a SELECT and never carry a data-modifying CTE.
    if first == "WITH" and "SELECT" not in words:
        raise SqlGuardError("WITH must be followed by a SELECT")

    forbidden = _FORBIDDEN_KEYWORDS.intersection(words)
    if forbidden:
        raise SqlGuardError(f"forbidden keyword(s): {', '.join(sorted(forbidden))}")

    # Inject a LIMIT if the (comment-stripped, whitespace-normalized) tail lacks one.
    normalized = " ".join(stmt.split())
    if not _LIMIT_TAIL.search(normalized):
        normalized = f"{normalized} LIMIT {int(row_limit)}"
    return normalized


def parse_readonly_sql(sql: str, *, row_limit: int = DEFAULT_ROW_LIMIT) -> str:
    """Authoritative guard: ``pglast`` AST check, with pure fallback.

    Import-guarded — when ``pglast`` is unavailable this delegates to the pure
    :func:`validate_readonly_sql`. When present, it additionally asserts the AST
    contains exactly one ``SelectStmt`` before applying the pure normalization.
    """
    try:
        import pglast  # type: ignore
        from pglast import ast as pg_ast  # type: ignore
    except Exception:  # pragma: no cover - exercised only without pglast
        return validate_readonly_sql(sql, row_limit=row_limit)

    try:
        tree = pglast.parse_sql(sql)
    except Exception as exc:  # pragma: no cover - needs pglast
        raise SqlGuardError(f"unparseable SQL: {exc}") from exc

    if len(tree) != 1:
        raise SqlGuardError(
            f"expected exactly one statement, found {len(tree)} (stacked SQL rejected)"
        )
    stmt = tree[0].stmt
    if not isinstance(stmt, pg_ast.SelectStmt):
        raise SqlGuardError(f"only SELECT statements are allowed (got {type(stmt).__name__})")

    # Pure validator still runs for keyword denylist + LIMIT injection.
    return validate_readonly_sql(sql, row_limit=row_limit)


# --- Narrow DB tool specs ------------------------------------------------------

_AGG_ENUM = ["avg", "min", "max", "raw"]

GET_METRIC_TIMESERIES = Tool(
    name="get_metric_timeseries",
    description=(
        "Fetch a downsampled time-series for one metric by LOINC (or local) code "
        "over a date range. Returns [epoch_ms, value] points (server-capped)."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "loinc": {"type": "string", "description": "LOINC or local code, e.g. 8867-4."},
            "start": {"type": "string", "description": "ISO-8601 start (inclusive), UTC."},
            "end": {"type": "string", "description": "ISO-8601 end (inclusive), UTC."},
            "agg": {
                "type": "string",
                "enum": _AGG_ENUM,
                "description": "Aggregation across the bucket.",
            },
        },
        "required": ["loinc", "start", "end", "agg"],
    },
)

GET_LATEST_LABS = Tool(
    name="get_latest_labs",
    description=(
        "Fetch the most recent verified lab value(s) for the given LOINC analyte "
        "codes (value + UCUM unit + reference range + collected_at)."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "loinc_codes": {
                "type": "array",
                "items": {"type": "string"},
                "description": "One or more LOINC analyte codes.",
            }
        },
        "required": ["loinc_codes"],
    },
)

GET_DAILY_METRICS = Tool(
    name="get_daily_metrics",
    description=(
        "Fetch the compact daily snapshot for a single source-local date: one flat "
        "row per metric (LOINC | display | value+UCUM | 7d trend)."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "date": {
                "type": "string",
                "description": "Source-local calendar date (YYYY-MM-DD).",
            }
        },
        "required": ["date"],
    },
)

RUN_READONLY_SQL = Tool(
    name="run_readonly_sql",
    description=(
        "Escape hatch: run ONE read-only SELECT against the health database on a "
        "SELECT-only role. Non-SELECT, multiple statements, and DDL/DML are "
        "rejected server-side; a LIMIT is injected automatically."
    ),
    parameters={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "sql": {"type": "string", "description": "A single SELECT statement."}
        },
        "required": ["sql"],
    },
)

# All DB tools, in registration order.
DB_TOOLS: tuple[Tool, ...] = (
    GET_METRIC_TIMESERIES,
    GET_LATEST_LABS,
    GET_DAILY_METRICS,
    RUN_READONLY_SQL,
)


def openai_tools(tools: tuple[Tool, ...] = DB_TOOLS) -> list[dict[str, Any]]:
    """Return all tools in OpenAI/local shape."""
    return [to_openai(t) for t in tools]


def anthropic_tools(tools: tuple[Tool, ...] = DB_TOOLS) -> list[dict[str, Any]]:
    """Return all tools in Anthropic shape."""
    return [to_anthropic(t) for t in tools]


__all__ = [
    "Tool",
    "NormalizedToolCall",
    "to_openai",
    "to_anthropic",
    "normalize_tool_call",
    "validate_readonly_sql",
    "parse_readonly_sql",
    "SqlGuardError",
    "DEFAULT_ROW_LIMIT",
    "GET_METRIC_TIMESERIES",
    "GET_LATEST_LABS",
    "GET_DAILY_METRICS",
    "RUN_READONLY_SQL",
    "DB_TOOLS",
    "openai_tools",
    "anthropic_tools",
]
