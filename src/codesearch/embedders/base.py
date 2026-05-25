"""EmbedderStrategy protocol — the interface every embedder must implement."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class EmbedderMetrics:
    embedding_cache_hits: int = 0
    embedding_cache_misses: int = 0
    api_calls: int = 0
    total_tokens: int = 0


class EmbedderStrategy(Protocol):
    strategy_id: str
    last_was_cached: bool
    metrics: EmbedderMetrics

    def embed_single(self, text: str, cache_key: str) -> list[float]:
        """Embed a single text, using cache_key for dedup."""
        ...

    def embed_batch(self, items: list[tuple[str, str]]) -> list[list[float]]:
        """Embed a batch of (text, cache_key) pairs."""
        ...
