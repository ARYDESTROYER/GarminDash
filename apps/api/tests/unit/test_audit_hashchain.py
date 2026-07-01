"""Pure-logic tests for the append-only audit hash chain (no database).

Covers: genesis linkage, hash determinism, chain integrity verification, tamper
detection, and that only hash-relevant fields perturb the hash.
"""

from __future__ import annotations

from datetime import UTC, datetime

from hypothesis import given
from hypothesis import strategies as st

from garmindash.repository.audit import (
    AUDIT_HASH_FIELDS,
    GENESIS_HASH,
    canonical_audit_row,
    compute_row_hash,
    verify_chain,
)


def _row(**over):
    base = {
        "recorded": datetime(2026, 7, 2, 10, 0, tzinfo=UTC).isoformat(),
        "action": "C",
        "outcome": 0,
        "provider": "ollama_chat",
        "model": "qwen3:32b",
        "is_egress": False,
        "request_hash": "a" * 64,
        "response_hash": "b" * 64,
        "input_tokens": 100,
        "output_tokens": 50,
    }
    base.update(over)
    return base


def _chain(rows):
    """Build a linked chain, stamping prev_hash/row_hash on each row in order."""
    prev = GENESIS_HASH
    out = []
    for r in rows:
        r = dict(r)
        r["prev_hash"] = prev
        r["row_hash"] = compute_row_hash(r, prev)
        prev = r["row_hash"]
        out.append(r)
    return out


def test_genesis_hash_is_64_zeros():
    assert GENESIS_HASH == "0" * 64
    assert len(GENESIS_HASH) == 64


def test_compute_row_hash_is_deterministic():
    r = _row()
    assert compute_row_hash(r, GENESIS_HASH) == compute_row_hash(r, GENESIS_HASH)


def test_compute_row_hash_is_64_hex():
    h = compute_row_hash(_row(), GENESIS_HASH)
    assert len(h) == 64
    int(h, 16)  # valid hex


def test_row_hash_depends_on_prev_hash():
    r = _row()
    assert compute_row_hash(r, GENESIS_HASH) != compute_row_hash(r, "f" * 64)


def test_row_hash_depends_on_content():
    a = compute_row_hash(_row(input_tokens=100), GENESIS_HASH)
    b = compute_row_hash(_row(input_tokens=101), GENESIS_HASH)
    assert a != b


def test_canonical_audit_row_ignores_non_hash_fields():
    # id / prev_hash / row_hash / unknown keys must not change the canonical form.
    r = _row()
    noisy = dict(r, id=99, prev_hash="x" * 64, row_hash="y" * 64, junk="ignored")
    assert canonical_audit_row(noisy) == canonical_audit_row(r)


def test_canonical_audit_row_absent_equals_none():
    r = _row()
    r_with_explicit_none = dict(r)
    for f in AUDIT_HASH_FIELDS:
        r_with_explicit_none.setdefault(f, None)
    assert canonical_audit_row(r) == canonical_audit_row(r_with_explicit_none)


def test_chain_links_prev_to_row_hash():
    chain = _chain([_row(input_tokens=i) for i in range(3)])
    assert chain[0]["prev_hash"] == GENESIS_HASH
    assert chain[1]["prev_hash"] == chain[0]["row_hash"]
    assert chain[2]["prev_hash"] == chain[1]["row_hash"]


def test_verify_chain_accepts_intact_chain():
    chain = _chain([_row(input_tokens=i) for i in range(5)])
    assert verify_chain(chain) is True


def test_verify_chain_accepts_empty():
    assert verify_chain([]) is True


def test_verify_chain_detects_content_tamper():
    chain = _chain([_row(input_tokens=i) for i in range(4)])
    # Tamper with a middle row's content without recomputing hashes.
    chain[2]["input_tokens"] = 9999
    assert verify_chain(chain) is False


def test_verify_chain_detects_reordering():
    chain = _chain([_row(input_tokens=i) for i in range(3)])
    reordered = [chain[1], chain[0], chain[2]]
    assert verify_chain(reordered) is False


def test_verify_chain_detects_deleted_row():
    chain = _chain([_row(input_tokens=i) for i in range(4)])
    # Drop the middle row: the next row's prev_hash no longer matches.
    broken = [chain[0], chain[1], chain[3]]
    assert verify_chain(broken) is False


def test_verify_chain_detects_row_hash_forgery():
    chain = _chain([_row(input_tokens=i) for i in range(3)])
    chain[1]["row_hash"] = "e" * 64
    assert verify_chain(chain) is False


def test_verify_chain_detects_broken_genesis_link():
    chain = _chain([_row()])
    chain[0]["prev_hash"] = "1" * 64
    assert verify_chain(chain) is False


@given(st.lists(st.integers(min_value=0, max_value=1_000_000), min_size=0, max_size=12))
def test_verify_chain_roundtrip_property(tokens):
    chain = _chain([_row(input_tokens=t) for t in tokens])
    assert verify_chain(chain) is True


@given(
    st.lists(st.integers(min_value=0, max_value=1000), min_size=2, max_size=8),
    st.integers(min_value=0, max_value=7),
)
def test_verify_chain_any_single_tamper_breaks(tokens, idx):
    chain = _chain([_row(input_tokens=t) for t in tokens])
    i = idx % len(chain)
    chain[i]["input_tokens"] = chain[i]["input_tokens"] + 1  # perturb content
    assert verify_chain(chain) is False
