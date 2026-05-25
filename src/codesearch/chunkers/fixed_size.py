"""Fixed-size chunker — split by token count with overlap.

Purpose:
    Baseline chunking strategy. Splits file content into equal-sized token
    windows with configurable overlap. No AST awareness — every chunk is
    a raw token window. This exists to compare against tree-sitter strategies
    so we can measure how much AST-awareness actually helps retrieval quality.

Hypothesis:
    AST-aware chunking (tree_sitter_function) should outperform fixed_size
    on conceptual and navigational queries because chunk boundaries align
    with semantic units. Fixed-size should be competitive on very large
    functions where tree-sitter falls back to splitting anyway.

Tunable options:
    max_chunk_tokens (default 1000):
        Maximum tokens per chunk. Larger = more context per chunk but
        fewer chunks per file. Trade-off between precision and recall.
    overlap_tokens (default 100):
        Token overlap between adjacent chunks. Prevents information loss
        at chunk boundaries. Higher overlap = more redundant embeddings.

Design doc: docs/plan/ingestion-pipeline.md § 3.5 (fixed_size)
"""

from __future__ import annotations

from codesearch.models import (
    Chunk,
    ChunkMetadata,
    compute_chunk_id,
    compute_content_hash,
)
from codesearch.tokenizers.base import TokenizerStrategy


class FixedSizeChunker:
    strategy_id = "fixed_size"

    def __init__(self, config: dict | None = None, tokenizer: TokenizerStrategy | None = None):
        config = config or {}
        self.max_chunk_tokens: int = config.get("max_chunk_tokens", 1000)
        self.overlap_tokens: int = config.get("overlap_tokens", 100)
        self.repo_id: str = config.get("repo_id", "")

        if tokenizer is None:
            from codesearch.tokenizers.character_estimate import CharacterEstimateTokenizer
            tokenizer = CharacterEstimateTokenizer()
        self.tokenizer = tokenizer

    def chunk(self, file_path: str, content: str, language: str) -> list[Chunk]:
        if not content.strip():
            return []

        tokens = self.tokenizer.encode(content)
        max_t = self.max_chunk_tokens
        overlap = self.overlap_tokens
        chunks: list[Chunk] = []
        start = 0
        lines = content.split("\n")

        while start < len(tokens):
            end = min(start + max_t, len(tokens))
            chunk_text = self.tokenizer.decode(tokens[start:end])

            # Compute approximate start/end line from character position
            prefix_text = self.tokenizer.decode(tokens[:start]) if start > 0 else ""
            start_line = prefix_text.count("\n") + 1
            end_line = start_line + chunk_text.count("\n")

            content_hash = compute_content_hash(chunk_text)
            chunk_id = compute_chunk_id(self.repo_id, file_path, content_hash, start_line)

            chunks.append(Chunk(
                chunk_id=chunk_id,
                repo_id=self.repo_id,
                file_path=file_path,
                language=language,
                content=chunk_text,
                start_line=start_line,
                end_line=end_line,
                token_count=end - start,
                content_hash=content_hash,
                metadata=ChunkMetadata(),
            ))

            if end >= len(tokens):
                break
            start += max_t - overlap

        return chunks
