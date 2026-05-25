"""Tokenizer strategies — configurable token counting for chunking and embedding."""

from __future__ import annotations

from codesearch.tokenizers.base import TokenizerStrategy
from codesearch.tokenizers.tiktoken_tokenizer import TiktokenCl100kTokenizer
from codesearch.tokenizers.character_estimate import CharacterEstimateTokenizer

TOKENIZER_REGISTRY: dict[str, type[TokenizerStrategy]] = {
    "tiktoken_cl100k": TiktokenCl100kTokenizer,
    "character_estimate": CharacterEstimateTokenizer,
}

__all__ = [
    "TOKENIZER_REGISTRY",
    "TokenizerStrategy",
    "TiktokenCl100kTokenizer",
    "CharacterEstimateTokenizer",
]
