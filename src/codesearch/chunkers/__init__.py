"""Chunker strategies — split source files into indexable chunks."""

from __future__ import annotations

from codesearch.chunkers.base import ChunkerStrategy
from codesearch.chunkers.fixed_size import FixedSizeChunker
from codesearch.chunkers.tree_sitter_function import TreeSitterFunctionChunker

CHUNKER_REGISTRY: dict[str, type[ChunkerStrategy]] = {
    "fixed_size": FixedSizeChunker,
    "tree_sitter_function": TreeSitterFunctionChunker,
}

__all__ = [
    "CHUNKER_REGISTRY",
    "ChunkerStrategy",
    "FixedSizeChunker",
    "TreeSitterFunctionChunker",
]
