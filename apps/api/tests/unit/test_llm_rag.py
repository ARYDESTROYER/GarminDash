"""Unit tests for the PURE RAG chunker + RRF + nomic prefixes."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from garmindash.llm.rag import (
    DEFAULT_MAX_CHUNK_TOKENS,
    DEFAULT_MIN_CHUNK_TOKENS,
    EMBED_DIM,
    SEARCH_DOCUMENT_PREFIX,
    SEARCH_QUERY_PREFIX,
    Chunk,
    chunk_text,
    count_tokens,
    prepare_document,
    prepare_query,
    reciprocal_rank_fusion,
)


def _words(n: int) -> str:
    return " ".join(f"w{i}" for i in range(n))


# --- chunker basics ------------------------------------------------------------


def test_empty_text_yields_no_chunks() -> None:
    assert chunk_text("") == []
    assert chunk_text("   \n\t ") == []


def test_short_text_single_chunk() -> None:
    chunks = chunk_text(_words(10), chunk_tokens=384)
    assert len(chunks) == 1
    assert chunks[0].token_count == 10
    assert chunks[0].index == 0


def test_chunk_size_within_band() -> None:
    chunks = chunk_text(_words(2000), chunk_tokens=384, overlap_ratio=0.2)
    assert len(chunks) > 1
    for c in chunks:
        assert c.token_count <= 384
    # All but the last are full-size, i.e. within the 256-512 policy band.
    for c in chunks[:-1]:
        assert DEFAULT_MIN_CHUNK_TOKENS <= c.token_count <= DEFAULT_MAX_CHUNK_TOKENS


def test_overlap_is_applied() -> None:
    chunks = chunk_text(_words(1000), chunk_tokens=100, overlap_ratio=0.2)
    # step = 80, so chunk 1 starts at token 80.
    assert chunks[0].start_token == 0
    assert chunks[1].start_token == 80
    # overlap region shared
    assert chunks[0].end_token > chunks[1].start_token


def test_chunks_cover_all_tokens() -> None:
    n = 777
    chunks = chunk_text(_words(n), chunk_tokens=200, overlap_ratio=0.2)
    assert chunks[0].start_token == 0
    assert chunks[-1].end_token == n


def test_metadata_copied_onto_every_chunk() -> None:
    chunks = chunk_text(_words(500), chunk_tokens=100, metadata={"doc_id": 7})
    assert all(c.metadata == {"doc_id": 7} for c in chunks)
    assert all(isinstance(c, Chunk) for c in chunks)


def test_zero_overlap_no_repeats() -> None:
    chunks = chunk_text(_words(300), chunk_tokens=100, overlap_ratio=0.0)
    assert [c.start_token for c in chunks] == [0, 100, 200]


def test_invalid_params_raise() -> None:
    with pytest.raises(ValueError):
        chunk_text("a b c", chunk_tokens=0)
    with pytest.raises(ValueError):
        chunk_text("a b c", overlap_ratio=1.0)
    with pytest.raises(ValueError):
        chunk_text("a b c", overlap_ratio=-0.1)


def test_high_overlap_terminates() -> None:
    # overlap 0.99 -> step clamps to 1, must still terminate and cover everything.
    chunks = chunk_text(_words(50), chunk_tokens=10, overlap_ratio=0.99)
    assert chunks[-1].end_token == 50


def test_count_tokens() -> None:
    assert count_tokens("") == 0
    assert count_tokens("one two three") == 3


# --- nomic prefixes ------------------------------------------------------------


def test_document_prefix() -> None:
    assert prepare_document("hello").startswith(SEARCH_DOCUMENT_PREFIX)


def test_query_prefix() -> None:
    assert prepare_query("hello").startswith(SEARCH_QUERY_PREFIX)


def test_embed_dim_constant() -> None:
    assert EMBED_DIM == 768


# --- RRF -----------------------------------------------------------------------


def test_rrf_fuses_and_ranks() -> None:
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["b", "a", "d"]], k=60)
    ids = [doc for doc, _ in fused]
    # 'a' and 'b' appear high in both -> ahead of c/d.
    assert set(ids[:2]) == {"a", "b"}
    assert set(ids) == {"a", "b", "c", "d"}


def test_rrf_empty() -> None:
    assert reciprocal_rank_fusion([]) == []
    assert reciprocal_rank_fusion([[]]) == []


def test_rrf_scores_descending() -> None:
    fused = reciprocal_rank_fusion([["x", "y", "z"]])
    scores = [s for _, s in fused]
    assert scores == sorted(scores, reverse=True)


# --- Hypothesis ----------------------------------------------------------------


@settings(max_examples=50)
@given(
    n=st.integers(min_value=1, max_value=3000),
    chunk=st.integers(min_value=16, max_value=512),
    overlap=st.floats(min_value=0.0, max_value=0.9),
)
def test_property_chunker_covers_and_bounds(n: int, chunk: int, overlap: float) -> None:
    chunks = chunk_text(_words(n), chunk_tokens=chunk, overlap_ratio=overlap)
    assert chunks  # non-empty input -> at least one chunk
    assert chunks[0].start_token == 0
    assert chunks[-1].end_token == n
    for c in chunks:
        assert 0 < c.token_count <= chunk
        assert c.end_token - c.start_token == c.token_count
