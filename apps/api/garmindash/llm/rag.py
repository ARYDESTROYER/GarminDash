"""RAG chunking (PURE) + import-guarded embedding/retrieval interface.

ARCHITECTURE.md §8.4, design/llm.md.

Only narrative/interpretation text is embedded; structured numeric analytes are
answered from FHIR rows with NO embeddings (routing lives in the query layer).

The chunker is PURE and unit-tested: 256-512 token chunks with 20% overlap,
approximated with a whitespace tokenizer so it imports on 3.11 with no heavy
deps. Embedding (nomic via Ollama) and pgvector retrieval are import-guarded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# nomic-embed-text-v1.5 REQUIRES these task prefixes (design/llm.md). Missing the
# prefix silently degrades retrieval quality.
SEARCH_DOCUMENT_PREFIX = "search_document: "
SEARCH_QUERY_PREFIX = "search_query: "

# Embedding config (halfvec(768) pgvector index, cosine).
EMBED_MODEL = "nomic-embed-text"
EMBED_DIM = 768
EMBED_NUM_CTX = 8192  # Ollama default 2048 silently truncates.

DEFAULT_CHUNK_TOKENS = 384  # within the 256-512 band
DEFAULT_MIN_CHUNK_TOKENS = 256
DEFAULT_MAX_CHUNK_TOKENS = 512
DEFAULT_OVERLAP_RATIO = 0.20

_TOKEN_RE = re.compile(r"\S+")


@dataclass(frozen=True, slots=True)
class Chunk:
    """A single text chunk with token bookkeeping."""

    text: str
    index: int
    token_count: int
    start_token: int
    end_token: int  # exclusive
    metadata: dict[str, Any] = field(default_factory=dict)


def count_tokens(text: str) -> int:
    """Approximate token count via whitespace splitting (pure, deterministic)."""
    return len(_TOKEN_RE.findall(text))


def chunk_text(
    text: str,
    *,
    chunk_tokens: int = DEFAULT_CHUNK_TOKENS,
    overlap_ratio: float = DEFAULT_OVERLAP_RATIO,
    metadata: dict[str, Any] | None = None,
) -> list[Chunk]:
    """Split ``text`` into overlapping token windows (PURE).

    Windows are ``chunk_tokens`` wide with ``overlap_ratio`` overlap (default 20%),
    matching the 256-512 token / 20%-overlap policy. The step never collapses to
    zero (guards against infinite loops when overlap == 1.0).

    Args:
        text: Source narrative text.
        chunk_tokens: Target window size in (whitespace) tokens.
        overlap_ratio: Fraction of the window shared with the previous chunk.
        metadata: Optional dict copied onto every chunk (e.g. doc id, LOINC codes).

    Returns:
        Ordered list of :class:`Chunk`. Empty/whitespace input -> ``[]``.
    """
    if chunk_tokens <= 0:
        raise ValueError("chunk_tokens must be positive")
    if not (0.0 <= overlap_ratio < 1.0):
        raise ValueError("overlap_ratio must be in [0.0, 1.0)")

    tokens = _TOKEN_RE.findall(text)
    if not tokens:
        return []

    step = max(1, int(round(chunk_tokens * (1.0 - overlap_ratio))))
    meta = dict(metadata or {})

    chunks: list[Chunk] = []
    start = 0
    n = len(tokens)
    idx = 0
    while start < n:
        end = min(start + chunk_tokens, n)
        window = tokens[start:end]
        chunks.append(
            Chunk(
                text=" ".join(window),
                index=idx,
                token_count=len(window),
                start_token=start,
                end_token=end,
                metadata=dict(meta),
            )
        )
        idx += 1
        if end >= n:
            break
        start += step
    return chunks


def prepare_document(text: str) -> str:
    """Prefix ingest text with ``search_document: `` (nomic requirement)."""
    return f"{SEARCH_DOCUMENT_PREFIX}{text}"


def prepare_query(text: str) -> str:
    """Prefix query text with ``search_query: `` (nomic requirement)."""
    return f"{SEARCH_QUERY_PREFIX}{text}"


# --- Reciprocal Rank Fusion (pure) --------------------------------------------


def reciprocal_rank_fusion(
    rankings: list[list[str]], *, k: int = 60
) -> list[tuple[str, float]]:
    """Fuse multiple ranked ID lists via RRF (k=60 default), highest score first.

    ``score(id) = sum(1 / (k + rank_i))`` over each ranking the id appears in
    (rank is 0-indexed within its list).
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


# --- Import-guarded embedding / retrieval interface ---------------------------


async def embed_documents(texts: list[str], *, api_base: str | None = None) -> list[list[float]]:
    """Embed ingest texts with nomic via Ollama (import-guarded).

    Applies the ``search_document: `` prefix and sets ``num_ctx=8192``. Requires
    ``litellm`` — raises a clear error otherwise so unit tests never import it.
    """
    return await _embed([prepare_document(t) for t in texts], api_base=api_base)


async def embed_query(text: str, *, api_base: str | None = None) -> list[float]:
    """Embed a query with nomic via Ollama (import-guarded); applies query prefix."""
    vectors = await _embed([prepare_query(text)], api_base=api_base)
    return vectors[0]


async def _embed(inputs: list[str], *, api_base: str | None) -> list[list[float]]:
    try:
        import litellm  # type: ignore
    except Exception as exc:  # pragma: no cover - requires the extra
        raise RuntimeError(
            "embedding requires the 'litellm' extra (import-guarded). "
            "Install litellm==1.80.11 to embed."
        ) from exc

    resp = await litellm.aembedding(
        model=f"ollama/{EMBED_MODEL}",
        input=inputs,
        api_base=api_base,
        num_ctx=EMBED_NUM_CTX,
    )
    data = resp["data"] if isinstance(resp, dict) else resp.data
    return [row["embedding"] if isinstance(row, dict) else row.embedding for row in data]


__all__ = [
    "Chunk",
    "chunk_text",
    "count_tokens",
    "prepare_document",
    "prepare_query",
    "reciprocal_rank_fusion",
    "embed_documents",
    "embed_query",
    "SEARCH_DOCUMENT_PREFIX",
    "SEARCH_QUERY_PREFIX",
    "EMBED_MODEL",
    "EMBED_DIM",
    "EMBED_NUM_CTX",
    "DEFAULT_CHUNK_TOKENS",
    "DEFAULT_MIN_CHUNK_TOKENS",
    "DEFAULT_MAX_CHUNK_TOKENS",
    "DEFAULT_OVERLAP_RATIO",
]
