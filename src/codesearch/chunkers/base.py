"""ChunkerStrategy protocol — the interface every chunker must implement."""

from __future__ import annotations

from typing import Protocol

from codesearch.models import Chunk


class ChunkerStrategy(Protocol):
    strategy_id: str

    def chunk(self, file_path: str, content: str, language: str) -> list[Chunk]:
        """Split file content into chunks."""
        ...
