"""None enrichment — no enrichments beyond identity. No LLM calls.

Purpose:
    Cheapest pipeline configuration. Produces only the identity enrichment
    (raw code → content_vector). Use this to test the pipeline end-to-end
    without incurring LLM costs for summaries or query predictions.

Hypothesis:
    Code-only embeddings provide a reasonable baseline. Comparing this
    against llm_summary enrichment quantifies the retrieval quality
    improvement that summaries provide.

Tunable options:
    None.

Design doc: docs/plan/ingestion-pipeline.md § 4.4 (none)
"""

from __future__ import annotations

from codesearch.enrichers.identity import IdentityEnrichment
from codesearch.models import Chunk, Enrichment, compute_enrichment_cache_key


class NoneEnrichment:
    """Passes through to IdentityEnrichment. Exists so config can say `type: none`."""

    strategy_id = "none"

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self._identity = IdentityEnrichment(config)

    def enrich(self, chunk: Chunk, config: dict | None = None) -> Enrichment:
        return self._identity.enrich(chunk, config or self.config)
