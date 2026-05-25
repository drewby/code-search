"""EnrichmentStrategy protocol — the interface every enricher must implement."""

from __future__ import annotations

from typing import Protocol

from codesearch.models import Chunk, Enrichment


class EnrichmentStrategy(Protocol):
    strategy_id: str

    def enrich(self, chunk: Chunk, config: dict) -> Enrichment:
        """Produce a single enrichment for a chunk."""
        ...
