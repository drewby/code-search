"""Character-estimate tokenizer — cheap fallback when exact counting isn't needed.

Purpose:
    Approximates token count as len(text) / chars_per_token (default 4).
    No library dependency. Use when exact token boundaries don't matter
    or when you want the fastest possible chunking without loading a
    tokenizer model.

Limitations:
    Cannot encode/decode — only counts. Raises NotImplementedError on
    encode()/decode(). The fixed_size chunker will fail if it needs to
    split at exact token boundaries with this tokenizer.

Tunable options:
    chars_per_token (default 4):
        Approximation ratio. 4 is a reasonable average for English code.
        CJK text may need ~2. Adjust based on target language mix.

Design doc: docs/plan/ingestion-pipeline.md § 3.4 (character_estimate)
"""

from __future__ import annotations


class CharacterEstimateTokenizer:
    strategy_id = "character_estimate"

    def __init__(self, config: dict | None = None):
        config = config or {}
        self.chars_per_token = config.get("chars_per_token", 4)

    def encode(self, text: str) -> list[int]:
        raise NotImplementedError("character_estimate does not support encode/decode")

    def decode(self, tokens: list[int]) -> str:
        raise NotImplementedError("character_estimate does not support encode/decode")

    def count_tokens(self, text: str) -> int:
        return max(1, len(text) // self.chars_per_token)
