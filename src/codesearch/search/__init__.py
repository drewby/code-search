"""Search and retrieval module.

Provides retriever and ranker strategy implementations for hybrid
code search (BM25 + vector via RRF), plus the strategy registries.
"""

from __future__ import annotations

from codesearch.search.base import (
    RankerStrategy,
    RetrieverStrategy,
    ScoredChunk,
)
from codesearch.search.sqlite_retriever import SQLiteRetriever
from codesearch.search.ranker import (
    CrossEncoderRanker,
    PassthroughRanker,
    RANKER_REGISTRY,
)

# Registry maps strategy_id → concrete class.
# The strategy_id encodes both backend and retrieval method.
RETRIEVER_REGISTRY: dict[str, type[RetrieverStrategy]] = {
    "sqlite_bm25_only": SQLiteRetriever,
    "sqlite_vector_only": SQLiteRetriever,
    "sqlite_hybrid_rrf": SQLiteRetriever,
    "sqlite_hybrid_rrf_summary": SQLiteRetriever,
}

__all__ = [
    "RetrieverStrategy",
    "RankerStrategy",
    "ScoredChunk",
    "SQLiteRetriever",
    "PassthroughRanker",
    "CrossEncoderRanker",
    "RETRIEVER_REGISTRY",
    "RANKER_REGISTRY",
]
