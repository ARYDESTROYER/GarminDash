"""Append-only, hash-chained ``audit_log`` writer (ARCHITECTURE.md §4.9).

The audit chain is tamper-evident: each row stores ``row_hash =
sha256(prev_hash || canonical_json(row))`` where ``prev_hash`` is the previous
row's ``row_hash`` (genesis uses a fixed zero hash). Any retroactive edit to a
row changes its hash and breaks every downstream link, which is detectable by a
verifier walking the chain.

The chain is **PHI-free**: only hashes (of already-redacted prompts) and
non-PHI metadata are stored — never raw values or prompt text.

The hashing / chaining logic (:func:`compute_row_hash`, :func:`canonical_audit_row`,
:func:`GENESIS_HASH`, :func:`verify_chain`) is **pure** and unit-tested with no
database. The async writer (:func:`write_audit`, :func:`get_last_hash`) touches the
DB and is exercised only under ``tests/integration``. Heavy imports (SQLAlchemy
async execution) are done locally inside the async functions so importing this
module stays clean for the unit suite.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from garmindash.repository.idempotency import canonical_json, sha256_hex

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = [
    "GENESIS_HASH",
    "AUDIT_HASH_FIELDS",
    "canonical_audit_row",
    "compute_row_hash",
    "verify_chain",
    "get_last_hash",
    "write_audit",
]

# Genesis link for the very first row (64 hex zeros — a valid CHAR(64)).
GENESIS_HASH = "0" * 64

# The subset of audit fields that participate in the chained hash. ``prev_hash``
# and ``row_hash`` are excluded (the hash is *over* the content, keyed by
# prev_hash separately); ``id`` and DB defaults are excluded because they are not
# known at hash time / are DB-assigned.
AUDIT_HASH_FIELDS: tuple[str, ...] = (
    "recorded",
    "type_code",
    "subtype_code",
    "action",
    "outcome",
    "outcome_desc",
    "agent_who",
    "agent_requestor",
    "agent_network_address",
    "agent_network_type",
    "source_observer",
    "purpose_of_event",
    "provider",
    "model",
    "is_egress",
    "egress_host",
    "request_hash",
    "response_hash",
    "input_tokens",
    "output_tokens",
    "cached_tokens",
    "latency_ms",
    "status",
    "entities",
    "metadata",
)


def canonical_audit_row(row: dict[str, Any]) -> str:
    """Return the JCS canonical JSON of the hash-relevant fields of ``row``.

    Only :data:`AUDIT_HASH_FIELDS` are included, so DB-assigned columns and the
    chain columns themselves cannot perturb the hash. Missing fields are treated
    as ``null`` (explicitly, so absence and ``None`` hash identically and the
    input dict need not carry every optional column).
    """
    canonical: dict[str, Any] = {field: row.get(field) for field in AUDIT_HASH_FIELDS}
    return canonical_json(canonical)


def compute_row_hash(row: dict[str, Any], prev_hash: str) -> str:
    """Compute ``sha256(prev_hash || canonical_json(row))`` for one audit row.

    ``prev_hash`` links this row to its predecessor; the canonical serialization
    covers only the hash-relevant fields (:data:`AUDIT_HASH_FIELDS`).
    """
    return sha256_hex(prev_hash + canonical_audit_row(row))


def verify_chain(rows: list[dict[str, Any]], *, genesis: str = GENESIS_HASH) -> bool:
    """Verify a list of audit rows forms an intact hash chain, in order.

    Each row must carry ``prev_hash`` and ``row_hash``. Returns ``True`` iff every
    row's ``prev_hash`` equals the prior row's ``row_hash`` (first row links to
    ``genesis``) **and** every ``row_hash`` recomputes correctly from its content.
    """
    prev = genesis
    for row in rows:
        if row.get("prev_hash") != prev:
            return False
        expected = compute_row_hash(row, prev)
        if row.get("row_hash") != expected:
            return False
        prev = expected
    return True


async def get_last_hash(session: AsyncSession, *, genesis: str = GENESIS_HASH) -> str:
    """Return the most recent ``row_hash`` in ``audit_log`` (genesis if empty).

    Ordered by ``id DESC`` (monotonic insert order) so it is stable regardless of
    ``recorded`` clock skew.
    """
    from sqlalchemy import text as _text

    result = await session.execute(
        _text("SELECT row_hash FROM audit_log ORDER BY id DESC LIMIT 1")
    )
    last = result.scalar_one_or_none()
    return last or genesis


async def write_audit(session: AsyncSession, row: dict[str, Any]) -> dict[str, Any]:
    """Append one audit row, chaining it onto the current tip.

    Reads the current tip hash, computes this row's ``prev_hash`` / ``row_hash``,
    stamps ``recorded`` (UTC) if absent, inserts, and returns the fully-populated
    row dict (including the computed hashes) for the caller to chain further.

    The row must already be PHI-free (only hashes of redacted content). The insert
    is append-only; ``REVOKE UPDATE, DELETE`` on the app role (applied in the
    migration) enforces immutability at the DB layer.
    """
    import json

    from sqlalchemy import text as _text

    prev_hash = await get_last_hash(session)

    row = dict(row)  # never mutate the caller's dict
    # Normalize ``recorded`` to a UTC ISO string so the hashed value and the stored
    # value are byte-identical (a datetime roundtrip through TIMESTAMPTZ can differ).
    recorded = row.get("recorded")
    if recorded is None:
        recorded = datetime.now(UTC)
    if isinstance(recorded, datetime):
        recorded = recorded.isoformat()
    row["recorded"] = recorded

    row_hash = compute_row_hash(row, prev_hash)
    row["prev_hash"] = prev_hash
    row["row_hash"] = row_hash

    # Explicit column list keeps the insert stable and PHI-scoped; unknown keys in
    # ``row`` are ignored so callers can pass extra context without a schema break.
    columns = (*AUDIT_HASH_FIELDS, "prev_hash", "row_hash")
    # JSONB columns must be bound as JSON text + cast (asyncpg won't adapt a dict
    # through a raw text() statement). ``metadata`` is the physical column name.
    _jsonb_cols = {"entities", "metadata"}
    value_exprs = []
    params: dict[str, Any] = {}
    for col in columns:
        val = row.get(col)
        if col in _jsonb_cols:
            params[col] = None if val is None else json.dumps(val)
            value_exprs.append(f"CAST(:{col} AS jsonb)")
        else:
            params[col] = val
            value_exprs.append(f":{col}")
    collist = ", ".join(columns)
    valuelist = ", ".join(value_exprs)

    await session.execute(
        _text(
            f"INSERT INTO audit_log ({collist}) VALUES ({valuelist}) "  # noqa: S608 - fixed collist
            "RETURNING id"
        ),
        params,
    )
    return row
