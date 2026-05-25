"""Reranking strategies: passthrough, cross-encoder, and registry.

Purpose:
    Re-score retrieved results using a more expensive model to improve
    ranking precision. Applied after retrieval (BM25/vector/hybrid) and
    before returning results to the user.

Strategies:
    passthrough:    No reranking. Returns retrieval order as-is. This is
                    the baseline — measures raw retrieval quality without
                    reranking overhead.
    cross_encoder:  Uses a cross-encoder model (e.g., ms-marco-MiniLM-L-6-v2)
                    to score each (query, chunk) pair. Adds ~100-200ms
                    latency. Expected: +5-15% NDCG over passthrough.

Hypothesis:
    Cross-encoder reranking provides meaningful quality improvement over
    raw hybrid retrieval, especially for conceptual queries where the
    initial ranking is noisy. The latency cost is acceptable for a
    research tool (not user-facing production search).

Open questions (see docs/plan/experiments.md):
    - EXP-005: Does cross_encoder reranking help more for certain query
      categories (conceptual vs navigational vs dependency)?
    - What is the latency p95 with cross_encoder on 100 results?

Design doc: docs/plan/search-retrieval.md § reranking
"""

from __future__ import annotations

from codesearch.search.base import ScoredChunk


# ---------------------------------------------------------------------------
# Passthrough (no-op) ranker
# ---------------------------------------------------------------------------

class PassthroughRanker:
    """Returns results exactly as received — no reranking."""

    strategy_id: str = "passthrough"

    def rank(
        self,
        query: str,
        candidates: list[ScoredChunk],
        *,
        top_k: int = 10,
        config: dict | None = None,
    ) -> list[ScoredChunk]:
        return candidates[:top_k]


# ---------------------------------------------------------------------------
# Cross-encoder ranker (lazy import of sentence-transformers)
# ---------------------------------------------------------------------------

class CrossEncoderRanker:
    """Reranks using a cross-encoder model.

    The model scores each (query, chunk.content) pair independently.
    Lazy-loads ``sentence-transformers`` to avoid import cost when not used.

    Default model: ``cross-encoder/ms-marco-MiniLM-L-6-v2`` — trained on
    MS MARCO (web search), not code, but out-of-domain cross-encoders still
    improve NDCG by 5-15% per IR literature.
    """

    strategy_id: str = "cross_encoder"

    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
    ) -> None:
        self.model_name = model_name
        self._model: object | None = None  # lazy

    def _get_model(self):  # type: ignore[no-untyped-def]
        if self._model is None:
            from sentence_transformers import CrossEncoder  # type: ignore[import-untyped]
            self._model = CrossEncoder(self.model_name)
        return self._model

    def rank(
        self,
        query: str,
        candidates: list[ScoredChunk],
        *,
        top_k: int = 10,
        top_n_input: int = 50,
        config: dict | None = None,
    ) -> list[ScoredChunk]:
        """Rerank top_n_input candidates and return top_k."""
        config = config or {}
        top_n_input = config.get("top_n_input", top_n_input)
        to_rerank = candidates[:top_n_input]

        if not to_rerank:
            return []

        model = self._get_model()
        pairs = [(query, sc.chunk.content) for sc in to_rerank]
        scores = model.predict(pairs)  # type: ignore[union-attr]

        for sc, score in zip(to_rerank, scores):
            sc.rerank_score = float(score)
            if "+rerank" not in sc.source:
                sc.source += "+rerank"

        reranked = sorted(to_rerank, key=lambda c: c.rerank_score or 0.0, reverse=True)
        # Update final score to rerank score
        for sc in reranked:
            sc.score = sc.rerank_score or sc.score

        return reranked[:top_k]


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

RANKER_REGISTRY: dict[str, type] = {
    "passthrough": PassthroughRanker,
    "cross_encoder": CrossEncoderRanker,
}
