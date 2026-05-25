"""IndexWriterStrategy protocol and metrics."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from codesearch.models import Chunk, Enrichment


@dataclass
class IndexWriterMetrics:
    docs_written: int = 0
    docs_deleted: int = 0
    docs_failed: int = 0


class IndexWriterStrategy(Protocol):
    strategy_id: str
    metrics: IndexWriterMetrics

    def add(self, chunk: Chunk, enrichments: list[Enrichment], vectors: dict[str, list[float]]) -> None:
        """Add a chunk with its enrichments and vectors to the index."""
        ...

    def delete_by_file(self, repo_id: str, file_path: str) -> None:
        """Delete all chunks for a given file."""
        ...

    def flush(self) -> None:
        """Flush any buffered writes."""
        ...

    def close(self) -> None:
        """Close connections."""
        ...
