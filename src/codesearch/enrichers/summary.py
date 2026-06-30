"""LLM summary enrichment — generates natural language descriptions of code chunks.

Purpose:
    Bridges the vocabulary gap between natural language queries and code.
    For each chunk, calls an LLM to produce:
    - A description of what the function/class does
    - Key concepts and behaviors

Hypothesis:
    Embedding an LLM-generated summary alongside the raw code improves recall
    for conceptual queries ("function that validates email") where the query
    terms don't appear in the source code.

Tunable options:
    - model: The LLM model to call (default: gpt-4o-mini via Azure OpenAI)
    - prompt_template: System prompt for the summarizer
    - max_tokens: Max response tokens (default: 150)

Design doc: docs/plan/ingestion-pipeline.md § 4.4 (summary)
"""

from __future__ import annotations

import hashlib
import logging
import os
import time

from codesearch.models import Chunk, Enrichment, compute_enrichment_cache_key

log = logging.getLogger(__name__)

_DEFAULT_SYSTEM_PROMPT = """You are a code documentation assistant. Given a code chunk, write a concise natural language summary describing:
1. What this code does (its purpose and behavior)
2. Key inputs and outputs
3. Important concepts or patterns used

Write 1-3 sentences. Be specific and technical. Do NOT include the code itself."""

_FILE_CONTEXT_PROMPT = """You are a code documentation assistant. Given a code chunk and its file path, write a concise natural language summary that:
1. Describes what this code does in the context of the file
2. Mentions the module/class/function hierarchy
3. Notes key dependencies or relationships

Write 1-3 sentences. Be specific and technical. Do NOT include the code itself."""


class SummaryEnrichment:
    """Generates LLM summaries of code chunks for improved semantic search."""

    strategy_id = "summary"

    def __init__(self, config: dict | None = None):
        self.config = config or {}
        self._client = None

    def _get_client(self):
        """Lazy-init the OpenAI client."""
        if self._client is not None:
            return self._client

        try:
            import openai
        except ImportError:
            raise RuntimeError("openai package required for summary enrichment")

        api_base = self.config.get("api_base") or os.environ.get("AZURE_OPENAI_ENDPOINT")
        api_version = self.config.get("api_version", "2024-06-01")

        # Try API key first, fall back to DefaultAzureCredential
        api_key_env = self.config.get("api_key_env", "AZURE_OPENAI_API_KEY")
        api_key = os.environ.get(api_key_env) or None  # treat empty string as missing

        if api_base:
            if api_key:
                self._client = openai.AzureOpenAI(
                    api_key=api_key,
                    azure_endpoint=api_base,
                    api_version=api_version,
                )
            else:
                # Use Azure AD token-based auth
                from azure.identity import DefaultAzureCredential, get_bearer_token_provider
                credential = DefaultAzureCredential()
                token_provider = get_bearer_token_provider(
                    credential, "https://cognitiveservices.azure.com/.default"
                )
                self._client = openai.AzureOpenAI(
                    azure_ad_token_provider=token_provider,
                    azure_endpoint=api_base,
                    api_version=api_version,
                )
        else:
            if not api_key:
                raise RuntimeError(f"Missing API key: {api_key_env}")
            self._client = openai.OpenAI(api_key=api_key)

        return self._client

    def enrich(self, chunk: Chunk, config: dict | None = None) -> Enrichment:
        cfg = config or self.config
        field_name = cfg.get("field_name", "summary_vector")
        version = cfg.get("enrichment_version", "v1")
        model = cfg.get("model", "gpt-4o-mini")
        max_tokens = cfg.get("max_tokens", 150)
        system_prompt = cfg.get("prompt_template", _DEFAULT_SYSTEM_PROMPT)

        # Build user message with context
        user_msg = f"File: {chunk.file_path}\nLanguage: {chunk.language}\n"
        if chunk.metadata.parent_scope:
            user_msg += f"Scope: {chunk.metadata.parent_scope}\n"
        user_msg += f"\n```{chunk.language}\n{chunk.content}\n```"

        client = self._get_client()

        # Check deployment name — for Azure, model == deployment name
        deployment = cfg.get("deployment", model)

        # Retry with exponential backoff for rate limits
        max_retries = 5
        for attempt in range(max_retries):
            try:
                response = client.chat.completions.create(
                    model=deployment,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_msg},
                    ],
                    max_tokens=max_tokens,
                    temperature=0.0,
                )
                break
            except Exception as e:
                if "429" in str(e) or "too_many_requests" in str(e).lower():
                    wait = 2 ** attempt  # 1, 2, 4, 8, 16 seconds
                    log.warning("Rate limited (attempt %d/%d), waiting %ds...",
                                attempt + 1, max_retries, wait)
                    time.sleep(wait)
                    if attempt == max_retries - 1:
                        raise
                else:
                    raise

        summary_text = response.choices[0].message.content.strip()

        cache_key = compute_enrichment_cache_key(
            chunk.content_hash, "summary", cfg.get("language", "en"), version,
        )

        return Enrichment(
            chunk_id=chunk.chunk_id,
            enrichment_type="summary",
            field_name=field_name,
            text=summary_text,
            language=cfg.get("language", "en"),
            model_id=model,
            enrichment_version=version,
            cache_key=cache_key,
        )
