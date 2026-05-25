"""Identity enrichment — returns chunk content as the enrichment text.

Purpose:
    The raw code chunk treated as an enrichment. Always present in every
    pipeline run. This is what gets embedded into the content_vector field,
    enabling code-to-code similarity search.

Hypothesis:
    Code embeddings alone are sufficient for navigational queries ("find
    function X"). Conceptual queries ("function that validates email") need
    additional enrichments (summaries, query predictions) to bridge the
    vocabulary gap between natural language and code syntax.

Tunable options:
    None — this is a pass-through. The chunk content is the enrichment text.

Design doc: docs/plan/ingestion-pipeline.md § 4.4 (identity)
"""

from __future__ import annotations

from codesearch.models import Chunk, Enrichment, compute_enrichment_cache_key


class IdentityEnrichment:
    strategy_id = "identity"

    def __init__(self, config: dict | None = None):
        self.config = config or {}

    def enrich(self, chunk: Chunk, config: dict | None = None) -> Enrichment:
        cfg = config or self.config
        field_name = cfg.get("field_name", "content_vector")
        version = cfg.get("enrichment_version", "v1")

        return Enrichment(
            chunk_id=chunk.chunk_id,
            enrichment_type="identity",
            field_name=field_name,
            text=chunk.content,
            language="code",
            model_id="none",
            enrichment_version=version,
            cache_key=compute_enrichment_cache_key(
                chunk.content_hash, "identity", "code", version
            ),
        )
