"""Base protocols and dataclasses for the search/retrieval layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from codesearch.models import Chunk


@dataclass
class ScoredChunk:
    """A chunk with retrieval and (optional) rerank scores."""

    chunk: Chunk
    score: float  # final score used for ordering
    source: str  # attribution: "bm25", "vector", "bm25+vector", etc.
    retrieval_score: float = 0.0
    rerank_score: float | None = None
    # Latency breakdown (populated by the pipeline)
    embed_ms: float = 0.0
    retrieve_ms: float = 0.0
    rerank_ms: float = 0.0

    @property
    def chunk_id(self) -> str:
        return self.chunk.chunk_id

    @property
    def file_path(self) -> str:
        return self.chunk.file_path


@runtime_checkable
class RetrieverStrategy(Protocol):
    """Protocol for all retriever implementations (Azure AI Search, SQLite, …)."""

    strategy_id: str

    def retrieve(
        self,
        query: str,
        query_vector: list[float] | None,
        *,
        top_k: int = 100,
        repo_id: str | None = None,
        language: str | None = None,
        config: dict | None = None,
    ) -> list[ScoredChunk]:
        """Return ranked results for *query*.

        Parameters
        ----------
        query:
            The raw user query text (used for BM25 / FTS5).
        query_vector:
            Pre-computed query embedding.  Required for vector and hybrid
            strategies; ignored by pure BM25.
        top_k:
            Maximum number of results to return.
        repo_id / language:
            Optional metadata filters.
        config:
            Arbitrary strategy-specific configuration.
        """
        ...


@runtime_checkable
class RankerStrategy(Protocol):
    """Protocol for result rerankers."""

    strategy_id: str

    def rank(
        self,
        query: str,
        candidates: list[ScoredChunk],
        *,
        top_k: int = 10,
        config: dict | None = None,
    ) -> list[ScoredChunk]:
        """Re-score and re-order *candidates* for *query*."""
        ...
