"""TokenizerStrategy protocol — the interface every tokenizer must implement."""

from __future__ import annotations

from typing import Protocol


class TokenizerStrategy(Protocol):
    strategy_id: str

    def encode(self, text: str) -> list[int]:
        """Encode text to token IDs."""
        ...

    def decode(self, tokens: list[int]) -> str:
        """Decode token IDs back to text."""
        ...

    def count_tokens(self, text: str) -> int:
        """Count the number of tokens in the text."""
        ...
