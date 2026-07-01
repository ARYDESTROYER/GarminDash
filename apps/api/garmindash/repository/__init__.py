"""Async repository layer: DB access with idempotent, priority-guarded upserts.

Submodules:

* :mod:`~garmindash.repository.observations` — source-agnostic priority-guarded
  upsert into the canonical ``observation`` fact table + timeseries / snapshot reads.
* :mod:`~garmindash.repository.labs` — ``lab_results`` mirror: ingest-key dedup,
  status lifecycle, trend-safety filter.
* :mod:`~garmindash.repository.audit` — append-only, hash-chained ``audit_log`` writer.
* :mod:`~garmindash.repository.idempotency` — pure deterministic keys + RFC 8785
  (JCS) canonical JSON + the priority-guard decision function.

Only the pure-logic helpers from :mod:`idempotency` are re-exported eagerly here;
they carry **no** heavy imports, so ``import garmindash.repository`` is safe under
the unit suite. The async DB functions are imported directly from their submodules
by callers (each does its heavy SQLAlchemy import locally).
"""

from __future__ import annotations

from garmindash.repository.idempotency import (
    SOURCE_PRIORITY,
    canonical_json,
    jcs_canonical,
    lab_ingest_key,
    observation_dedup_tuple,
    priority_wins,
    resolve_source_priority,
    sha256_hex,
)

__all__ = [
    "SOURCE_PRIORITY",
    "canonical_json",
    "jcs_canonical",
    "lab_ingest_key",
    "observation_dedup_tuple",
    "priority_wins",
    "resolve_source_priority",
    "sha256_hex",
]
