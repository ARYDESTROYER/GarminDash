"""GarminDash LLM layer (ARCHITECTURE.md §8, design/llm.md).

Provider-agnostic router built around one ``call_llm`` choke-point. The pure,
import-clean pieces (model registry, tool adapters, SQL guard, safety prompt +
crisis short-circuit, RAG chunker, and the consent/redaction/audit helpers) live
in submodules that carry NO heavy imports at module top so ``tests/unit`` can
import them on Python 3.11 without ``litellm`` / embedding backends installed.

Heavy dependencies (``litellm``, embedding clients, ``pglast``) are guarded with
local imports inside functions and degrade to pure fallbacks.
"""

from __future__ import annotations

__all__ = [
    "registry",
    "tools",
    "safety",
    "gateway",
    "rag",
]
