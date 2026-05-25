"""Embedder strategies — convert text into vector embeddings."""

from __future__ import annotations

from codesearch.embedders.base import EmbedderStrategy
from codesearch.embedders.openai_embedder import OpenAIEmbedder

EMBEDDER_REGISTRY: dict[str, type[EmbedderStrategy]] = {
    "text-embedding-3-small": OpenAIEmbedder,
    "text-embedding-3-large": OpenAIEmbedder,
    "openai": OpenAIEmbedder,
}

__all__ = [
    "EMBEDDER_REGISTRY",
    "EmbedderStrategy",
    "OpenAIEmbedder",
]
