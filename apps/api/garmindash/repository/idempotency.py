"""Deterministic idempotency keys + RFC 8785 (JCS) canonical JSON.

Pure logic, **no heavy imports** (no asyncpg / SQLAlchemy engine at module top):
these helpers are unit-tested directly and are also imported by the DB-touching
repository modules to compute dedup keys before an upsert.

Two idempotency mechanisms live here, mirroring ARCHITECTURE.md §5.3 and §7.4:

* **Observation upsert** dedup is anchored on the *natural* unique tuple
  ``(effective_date, user_id, loinc_code, series_offset)`` plus a
  :func:`source_priority`-guarded ``ON CONFLICT ... DO UPDATE``. The priority
  decision is factored out into :func:`priority_wins` so it can be tested
  without a database.
* **Lab analyte** dedup is a content hash: SHA-256 over the
  `RFC 8785 <https://www.rfc-editor.org/rfc/rfc8785>`_ (JCS) canonical JSON of
  the identifying tuple, stored as ``lab_results.ingest_key CHAR(64)`` under
  ``UNIQUE (ingest_key, collected_at)`` (the hypertable partition column must be
  in the unique index; the upsert's ``ON CONFLICT`` uses the same arbiter).
  :func:`lab_ingest_key` is the ONE canonical implementation of this key —
  every other call site (``ingest.labs.pipeline.dedup_key``) must delegate to
  it, never re-hash, so pipeline, repository, and mock store always agree.

The canonicalizer here is a small, self-contained JCS implementation: keys sorted
by UTF-16 code unit, no insignificant whitespace, and I-JSON number formatting
(the ECMAScript ``Number.prototype.toString`` shortest round-trip). It is
deterministic across processes so re-imports/replays produce identical keys.
"""

from __future__ import annotations

import hashlib
import math
from datetime import date, datetime
from typing import Any

__all__ = [
    "SOURCE_PRIORITY",
    "canonical_json",
    "jcs_canonical",
    "sha256_hex",
    "observation_dedup_tuple",
    "lab_ingest_key",
    "priority_wins",
    "resolve_source_priority",
]

# Source priority (ARCHITECTURE.md §5.3 / repository contract). Higher wins.
#   connect_api : recent/corrected days the API can still return
#   gdpr_export : deep history the API can no longer return
#   lab_pdf / manual : human-anchored truth, always wins
SOURCE_PRIORITY: dict[str, int] = {
    "connect_api": 20,
    "gdpr_export": 10,
    "lab_pdf": 30,
    "manual": 30,
}


def resolve_source_priority(source: str) -> int:
    """Return the numeric priority for a ``source`` string.

    Raises ``KeyError`` on an unknown source rather than silently defaulting, so
    a mistyped source surfaces loudly instead of corrupting the priority guard.
    """
    try:
        return SOURCE_PRIORITY[source]
    except KeyError as exc:  # pragma: no cover - defensive
        raise KeyError(
            f"unknown source {source!r}; expected one of {sorted(SOURCE_PRIORITY)}"
        ) from exc


# --------------------------------------------------------------------------- #
# RFC 8785 (JCS) canonical JSON
# --------------------------------------------------------------------------- #


def _format_number(value: int | float) -> str:
    """Serialize a number per JCS / ECMAScript ``Number`` shortest round-trip.

    ``bool`` is intentionally *not* handled here (callers route it to ``true`` /
    ``false``). ``NaN`` / ``Infinity`` are not valid JSON numbers and are rejected.
    """
    if isinstance(value, bool):  # pragma: no cover - guarded by callers
        raise TypeError("bool must be serialized as a JSON literal, not a number")
    if isinstance(value, int):
        return str(value)
    if math.isnan(value) or math.isinf(value):
        raise ValueError("NaN and Infinity are not permitted in canonical JSON")
    # Integral floats render without a trailing ``.0`` (JCS: 1.0 -> "1").
    if value == int(value) and abs(value) < 1e16:
        return str(int(value))
    # Python's ``repr`` yields the shortest string that round-trips a float,
    # matching ECMAScript's shortest-representation requirement for our range.
    return repr(value)


def _escape_string(value: str) -> str:
    """Escape a string per RFC 8785 §3.2.2.2 (minimal escaping, lowercase hex)."""
    out = ['"']
    for ch in value:
        code = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == "\\":
            out.append("\\\\")
        elif ch == "\b":
            out.append("\\b")
        elif ch == "\f":
            out.append("\\f")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif code < 0x20:
            out.append(f"\\u{code:04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _normalize(value: Any) -> Any:
    """Coerce common non-JSON scalars into JCS-serializable primitives."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _canonical(value: Any) -> str:
    """Recursively serialize ``value`` to a JCS canonical JSON fragment."""
    value = _normalize(value)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return _format_number(value)
    if isinstance(value, str):
        return _escape_string(value)
    if isinstance(value, dict):
        # Keys sorted by UTF-16 code units. For the BMP-only strings used as keys
        # here, Python's default (code-point) ordering coincides with UTF-16.
        items = []
        for key in value:
            if not isinstance(key, str):
                raise TypeError(f"object keys must be strings, got {type(key).__name__}")
        for key in sorted(value.keys(), key=_utf16_sort_key):
            items.append(f"{_escape_string(key)}:{_canonical(value[key])}")
        return "{" + ",".join(items) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(_canonical(v) for v in value) + "]"
    raise TypeError(f"cannot canonicalize value of type {type(value).__name__}")


def _utf16_sort_key(s: str) -> list[int]:
    """UTF-16 code-unit sort key (JCS orders object keys by UTF-16 units)."""
    return list(s.encode("utf-16-be"))


def canonical_json(obj: Any) -> str:
    """Return the RFC 8785 (JCS) canonical JSON string for ``obj``.

    Deterministic and stable: object keys are sorted by UTF-16 code unit, there is
    no insignificant whitespace, and numbers use the shortest round-tripping form.
    """
    return _canonical(obj)


# Alias matching the repository contract's naming.
def jcs_canonical(obj: Any) -> str:
    """Alias of :func:`canonical_json` (RFC 8785 / JCS)."""
    return canonical_json(obj)


def sha256_hex(data: str | bytes) -> str:
    """Return the lowercase hex SHA-256 digest of ``data``."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- #
# Observation dedup tuple
# --------------------------------------------------------------------------- #


def observation_dedup_tuple(
    *,
    effective_date: date,
    user_id: int,
    loinc_code: str,
    series_offset: int = 0,
) -> tuple[str, int, str, int]:
    """Return the natural unique tuple for an observation row.

    Mirrors the DB ``UNIQUE (effective_date, user_id, loinc_code, series_offset)``.
    ``series_offset`` uses the non-NULL sentinel ``0`` for daily rollups so that
    NULLs are never involved in dedup.
    """
    return (effective_date.isoformat(), user_id, loinc_code, series_offset)


# --------------------------------------------------------------------------- #
# Lab dedup key
# --------------------------------------------------------------------------- #


def _iso_date_trunc(value: date | datetime | str) -> str:
    """Truncate an effective time to an ISO date string (draw-date granularity)."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    # Already a string; keep only the date portion if a full timestamp was passed.
    return value[:10]


def lab_ingest_key(
    *,
    patient_id: str | int,
    code_system: str,
    code: str,
    effective: date | datetime | str,
    value: float | int | str | None,
    unit: str | None,
    specimen: str | None = None,
    component_key: str | None = None,
) -> str:
    """Compute the SHA-256 ``ingest_key`` for a lab analyte (ARCHITECTURE §7.4).

    THE canonical implementation — ``ingest.labs.pipeline.dedup_key`` delegates
    here (qualitative results travel in the ``value`` slot as strings; JCS keeps
    numbers and strings distinct). The key is the SHA-256 over the JCS canonical
    JSON of the identifying tuple: ``{patient_id, code_system, code,
    effective(date-truncated), value, unit, specimen?, component_key?}``.
    Optional fields are included only when present so keys stay stable across
    schema evolution. Enforced via ``UNIQUE (ingest_key, collected_at)`` +
    ``ON CONFLICT (ingest_key, collected_at)`` in ``repository.labs``.
    """
    payload: dict[str, Any] = {
        "patient_id": str(patient_id),
        "code_system": code_system,
        "code": code,
        "effective": _iso_date_trunc(effective),
        "value": value,
        "unit": unit,
    }
    if specimen is not None:
        payload["specimen"] = specimen
    if component_key is not None:
        payload["component_key"] = component_key
    return sha256_hex(canonical_json(payload))


# --------------------------------------------------------------------------- #
# Priority guard (pure decision function)
# --------------------------------------------------------------------------- #


def priority_wins(*, incoming_priority: int, existing_priority: int) -> bool:
    """Decide whether an incoming row should overwrite an existing one.

    This is the Python mirror of the SQL guard
    ``WHERE EXCLUDED.source_priority >= observation.source_priority``: an incoming
    row wins on ``>=`` so a same-source re-import is a (harmless) no-op overwrite
    with identical data, while a *lower*-priority source can never clobber a
    higher-priority value (e.g. GDPR history must not overwrite a corrected
    connect_api day, and nothing overwrites a manual/lab value).
    """
    return incoming_priority >= existing_priority
