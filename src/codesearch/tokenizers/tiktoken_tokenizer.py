"""Tiktoken cl100k_base tokenizer — for OpenAI text-embedding-3-* models.

Purpose:
    Accurate token counting for OpenAI embedding models. Used by the
    chunker to split at correct token boundaries (max_chunk_tokens) and
    by the embedder for cost estimation. Uses the cl100k_base encoding
    which matches text-embedding-3-small/large and gpt-4o-mini.

When to use:
    Pair with OpenAI embedders. If using Voyage or other non-OpenAI
    models, use sentencepiece or character_estimate instead. Mismatched
    tokenizers cause chunk sizes to diverge from embedding context limits.

Design doc: docs/plan/ingestion-pipeline.md § 3.4 (TokenizerStrategy)
"""

from __future__ import annotations


class TiktokenCl100kTokenizer:
    strategy_id = "tiktoken_cl100k"

    def __init__(self, config: dict | None = None):
        import tiktoken

        self.enc = tiktoken.get_encoding("cl100k_base")

    def encode(self, text: str) -> list[int]:
        return self.enc.encode(text)

    def decode(self, tokens: list[int]) -> str:
        return self.enc.decode(tokens)

    def count_tokens(self, text: str) -> int:
        return len(self.enc.encode(text))
