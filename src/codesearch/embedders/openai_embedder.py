"""OpenAI embedder — calls OpenAI API with batching, rate limiting, and caching.

Purpose:
    Embeds text (code chunks, summaries, query predictions) into vector
    space using OpenAI's text-embedding models. Supports both direct
    OpenAI API and Azure OpenAI endpoints. Includes content-hash caching
    to avoid redundant API calls on incremental re-indexing.

Hypothesis:
    text-embedding-3-small is the cost-effective baseline. text-embedding-3-
    large may produce better retrieval quality at higher cost and storage.
    Voyage Code 3 (separate embedder) is expected to outperform on code-
    specific queries due to code-optimized training. These are compared
    via the eval harness.

Tunable options:
    model (default "text-embedding-3-small"):
        OpenAI model ID. Options: text-embedding-3-small (1536 dims),
        text-embedding-3-large (3072 dims).
    dimensions (optional):
        Matryoshka dimension reduction. Truncate and re-normalize for
        smaller storage. Only works with v3 models.
    batch_size (default 100):
        Texts per API call. Max 2048 supported, but smaller batches
        give better error isolation and progress tracking.
    max_retries (default 3):
        Retry count on 429/5xx errors with exponential backoff.

Open questions (see docs/plan/experiments.md):
    - EXP-008: OpenAI v3-large vs Voyage Code 3 — which wins for code?
    - EXP-009: Matryoshka truncation — is 1536 dims close enough to 3072?

Design doc: docs/plan/ingestion-pipeline.md § 5
"""

from __future__ import annotations

import logging
import os
import struct
import time

from codesearch.embedders.base import EmbedderMetrics
from codesearch.models import EmbedderConfig

log = logging.getLogger(__name__)


class _RateLimiter:
    """Simple token-bucket rate limiter based on requests per minute."""

    def __init__(self, rpm: int):
        self.interval = 60.0 / max(rpm, 1)
        self.last_request = 0.0

    def wait(self) -> None:
        elapsed = time.time() - self.last_request
        if elapsed < self.interval:
            time.sleep(self.interval - elapsed)
        self.last_request = time.time()


class _EmbeddingCache:
    """In-memory cache for embeddings keyed by (cache_key, model_id).

    A persistent cache (SQLite / PostgreSQL) is handled by the MetadataStore.
    This provides a per-run in-memory layer.
    """

    def __init__(self) -> None:
        self._store: dict[str, list[float]] = {}

    def get(self, cache_key: str, model_id: str) -> list[float] | None:
        return self._store.get(f"{cache_key}:{model_id}")

    def put(self, cache_key: str, model_id: str, vector: list[float]) -> None:
        self._store[f"{cache_key}:{model_id}"] = vector


class OpenAIEmbedder:
    """Embedder that calls the OpenAI embeddings API."""

    strategy_id = "openai"

    def __init__(self, config: EmbedderConfig | dict | None = None):
        if isinstance(config, EmbedderConfig):
            self.model_id = config.model_id
            api_key_env = config.api_key_env
            api_base = config.api_base
            api_base_env = config.api_base_env
            self.batch_size = config.batch_size
            self.max_retries = config.max_retries
            self.dimensions = config.dimensions
            rpm = config.rpm
        elif isinstance(config, dict):
            self.model_id = config.get("model_id", "text-embedding-3-small")
            api_key_env = config.get("api_key_env", "OPENAI_API_KEY")
            api_base = config.get("api_base")
            api_base_env = config.get("api_base_env")
            self.batch_size = config.get("batch_size", 100)
            self.max_retries = config.get("max_retries", 3)
            self.dimensions = config.get("dimensions")
            rpm = config.get("rpm", 500)
        else:
            self.model_id = "text-embedding-3-small"
            api_key_env = "OPENAI_API_KEY"
            api_base = None
            api_base_env = None
            self.batch_size = 100
            self.max_retries = 3
            self.dimensions = None
            rpm = 500

        self._rate_limiter = _RateLimiter(rpm)
        self._cache = _EmbeddingCache()
        self.metrics = EmbedderMetrics()
        self.last_was_cached = False

        # --- Build the OpenAI client once (auth priority below) ---
        self._client = self._build_client(api_key_env, api_base, api_base_env)

    # ------------------------------------------------------------------
    # Client construction — auth priority:
    #   1. Azure endpoint + DefaultAzureCredential (az login / managed identity)
    #   2. Azure endpoint + API key
    #   3. Direct OpenAI API with key
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_azure_endpoint(
        api_base: str | None,
        api_base_env: str | None,
    ) -> str:
        """Return the Azure OpenAI endpoint or empty string."""
        if api_base:
            return api_base
        if api_base_env:
            val = os.environ.get(api_base_env, "")
            if val:
                return val
        return os.environ.get("AZURE_OPENAI_ENDPOINT", "")

    def _build_client(
        self,
        api_key_env: str,
        api_base: str | None,
        api_base_env: str | None,
    ):
        import openai

        azure_endpoint = self._resolve_azure_endpoint(api_base, api_base_env)
        api_key = os.environ.get(api_key_env, "")

        # --- Priority 1: Azure endpoint + Azure AD token ---
        if azure_endpoint:
            try:
                from azure.identity import DefaultAzureCredential, get_bearer_token_provider

                credential = DefaultAzureCredential()
                # Eagerly verify we can get a token (the provider itself is lazy)
                credential.get_token("https://cognitiveservices.azure.com/.default")
                token_provider = get_bearer_token_provider(
                    credential, "https://cognitiveservices.azure.com/.default"
                )
                log.info(
                    "Using Azure AD auth (DefaultAzureCredential) for %s",
                    azure_endpoint,
                )
                return openai.AzureOpenAI(
                    azure_ad_token_provider=token_provider,
                    azure_endpoint=azure_endpoint,
                    api_version="2024-06-01",
                    api_key="AZURE_AD",  # sentinel — SDK requires non-empty value
                )
            except Exception as exc:
                log.debug("Azure AD auth unavailable (%s), trying API key", exc)

            # --- Priority 2: Azure endpoint + API key ---
            if api_key:
                log.info("Using Azure OpenAI API key auth for %s", azure_endpoint)
                return openai.AzureOpenAI(
                    api_key=api_key,
                    azure_endpoint=azure_endpoint,
                    api_version="2024-06-01",
                )

            raise RuntimeError(
                f"Azure endpoint is set ({azure_endpoint}) but neither "
                "DefaultAzureCredential nor an API key is available. "
                "Run 'az login' or set the API key env var."
            )

        # --- Priority 3: Direct OpenAI with API key ---
        if api_key:
            log.info("Using direct OpenAI API key auth")
            return openai.OpenAI(api_key=api_key)

        raise RuntimeError(
            f"No Azure endpoint (AZURE_OPENAI_ENDPOINT) or API key "
            f"({api_key_env}) found. Either set AZURE_OPENAI_ENDPOINT "
            "and run 'az login', or set the API key."
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def embed_single(self, text: str, cache_key: str) -> list[float]:
        """Embed a single text, checking the in-memory cache first."""
        cached = self._cache.get(cache_key, self.model_id)
        if cached is not None:
            self.metrics.embedding_cache_hits += 1
            self.last_was_cached = True
            return cached

        vector = self._call_api([text])[0]
        self._cache.put(cache_key, self.model_id, vector)
        self.metrics.embedding_cache_misses += 1
        self.last_was_cached = False
        return vector

    def embed_batch(self, items: list[tuple[str, str]]) -> list[list[float]]:
        """Embed a batch of (text, cache_key) pairs, caching along the way."""
        results: list[list[float] | None] = [None] * len(items)
        uncached_indices: list[int] = []
        uncached_texts: list[str] = []

        for i, (text, cache_key) in enumerate(items):
            cached = self._cache.get(cache_key, self.model_id)
            if cached is not None:
                results[i] = cached
                self.metrics.embedding_cache_hits += 1
            else:
                uncached_indices.append(i)
                uncached_texts.append(text)

        # Embed uncached items in batches
        for batch_start in range(0, len(uncached_texts), self.batch_size):
            batch = uncached_texts[batch_start : batch_start + self.batch_size]
            vectors = self._call_api(batch)

            for j, vector in enumerate(vectors):
                idx = uncached_indices[batch_start + j]
                results[idx] = vector
                cache_key = items[idx][1]
                self._cache.put(cache_key, self.model_id, vector)
                self.metrics.embedding_cache_misses += 1

        return results  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _call_api(self, texts: list[str]) -> list[list[float]]:
        """Call the OpenAI embeddings API with retry and rate limiting."""
        import openai

        embed_kwargs: dict = {"model": self.model_id, "input": texts}
        if self.dimensions is not None:
            embed_kwargs["dimensions"] = self.dimensions

        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            self._rate_limiter.wait()
            try:
                response = self._client.embeddings.create(**embed_kwargs)
                self.metrics.api_calls += 1
                if response.usage:
                    self.metrics.total_tokens += response.usage.total_tokens
                vectors = [item.embedding for item in response.data]
                return vectors
            except openai.RateLimitError as e:
                last_error = e
                wait = 2**attempt
                log.warning("Rate limited (attempt %d/%d), waiting %ds", attempt + 1, self.max_retries, wait)
                time.sleep(wait)
            except openai.APIError as e:
                last_error = e
                wait = 2**attempt
                log.warning("API error (attempt %d/%d): %s, waiting %ds", attempt + 1, self.max_retries, e, wait)
                time.sleep(wait)

        raise RuntimeError(f"OpenAI API failed after {self.max_retries} retries: {last_error}")


def serialize_vector(vector: list[float]) -> bytes:
    """Pack a float vector into bytes for BLOB storage."""
    return struct.pack(f"{len(vector)}f", *vector)


def deserialize_vector(data: bytes) -> list[float]:
    """Unpack bytes into a float vector."""
    count = len(data) // 4
    return list(struct.unpack(f"{count}f", data))
