"""YAML config loader with environment variable interpolation."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

import yaml

from codesearch.models import (
    ChunkerConfig,
    EmbedderConfig,
    EnrichmentConfig,
    IndexConfig,
    PipelineConfig,
    RankerConfig,
    RepoConfig,
    RetrieverConfig,
    SyncConfig,
    TokenizerConfig,
)

log = logging.getLogger(__name__)

_ENV_PATTERN = re.compile(r"\$\{(\w+)\}")


def _interpolate_env(value: str) -> str:
    """Replace ${VAR_NAME} with the environment variable value."""
    def _replace(match: re.Match) -> str:
        var_name = match.group(1)
        env_val = os.environ.get(var_name)
        if env_val is None:
            log.warning("Environment variable %s is not set", var_name)
            return match.group(0)  # Leave as-is
        return env_val
    return _ENV_PATTERN.sub(_replace, value)


def _interpolate_dict(d: dict) -> dict:
    """Recursively interpolate environment variables in a dict."""
    result = {}
    for k, v in d.items():
        if isinstance(v, str):
            result[k] = _interpolate_env(v)
        elif isinstance(v, dict):
            result[k] = _interpolate_dict(v)
        elif isinstance(v, list):
            result[k] = [
                _interpolate_env(item) if isinstance(item, str)
                else _interpolate_dict(item) if isinstance(item, dict)
                else item
                for item in v
            ]
        else:
            result[k] = v
    return result


def load_config(config_path: str | Path) -> PipelineConfig:
    """Load a YAML config file and return a PipelineConfig dataclass."""
    path = Path(config_path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with open(path) as f:
        raw = yaml.safe_load(f)

    if raw is None:
        raw = {}

    raw = _interpolate_dict(raw)

    # Parse repos
    repos = [
        RepoConfig(
            repo_id=r.get("repo_id", r.get("url", "").split("/")[-1].replace(".git", "")),
            url=r["url"],
            branch=r.get("branch", "main"),
        )
        for r in raw.get("repos", [])
    ]

    # Parse sync config
    sync_raw = raw.get("sync", {})
    sync = SyncConfig(
        repos_dir=sync_raw.get("repos_dir", "./data/repos"),
        max_file_size_bytes=sync_raw.get("max_file_size_bytes", 1_000_000),
        exclude_patterns=sync_raw.get("exclude_patterns", SyncConfig().exclude_patterns),
    )

    # Parse tokenizer config
    tok_raw = raw.get("tokenizer", {})
    tokenizer = TokenizerConfig(
        strategy=tok_raw.get("strategy", "tiktoken_cl100k"),
        params={k: v for k, v in tok_raw.items() if k != "strategy"},
    )

    # Parse chunker config
    chk_raw = raw.get("chunker", {})
    chunker = ChunkerConfig(
        strategy=chk_raw.get("strategy", "tree_sitter_function"),
        max_chunk_tokens=chk_raw.get("max_chunk_tokens", 1000),
        min_chunk_tokens=chk_raw.get("min_chunk_tokens", 50),
        overlap_tokens=chk_raw.get("overlap_tokens", 100),
        params={k: v for k, v in chk_raw.items()
                if k not in ("strategy", "max_chunk_tokens", "min_chunk_tokens", "overlap_tokens")},
    )

    # Parse enrichments
    enrichments_raw = raw.get("enrichments", [
        {"type": "identity", "field_name": "content_vector", "language": "code"},
    ])
    enrichments = [
        EnrichmentConfig(
            enrichment_type=e["type"],
            field_name=e.get("field_name", "content_vector"),
            language=e.get("language", "code"),
            enabled=e.get("enabled", True),
            embedder=e.get("embedder"),
            params=e.get("params", {}),
        )
        for e in enrichments_raw
    ]

    # Parse embedder config
    emb_raw = raw.get("embedder", {})
    embedder = EmbedderConfig(
        model_id=emb_raw.get("model_id", "text-embedding-3-small"),
        api_key_env=emb_raw.get("api_key_env", "OPENAI_API_KEY"),
        api_base=emb_raw.get("api_base"),
        api_base_env=emb_raw.get("api_base_env"),
        batch_size=emb_raw.get("batch_size", 100),
        max_retries=emb_raw.get("max_retries", 3),
        rpm=emb_raw.get("rpm", 500),
        dimensions=emb_raw.get("dimensions"),
        params={k: v for k, v in emb_raw.items()
                if k not in ("model_id", "api_key_env", "api_base", "api_base_env",
                             "batch_size", "max_retries", "rpm", "dimensions")},
    )

    # Parse index config
    idx_raw = raw.get("index", {})
    index = IndexConfig(
        target=idx_raw.get("target", "sqlite"),
        db_path=idx_raw.get("db_path", "./data/codesearch.db"),
        search_service=idx_raw.get("search_service", ""),
        index_name=idx_raw.get("index_name", ""),
        api_key_env=idx_raw.get("api_key_env", ""),
        params={k: v for k, v in idx_raw.items()
                if k not in ("target", "db_path", "search_service", "index_name", "api_key_env")},
    )

    # Parse retriever config
    ret_raw = raw.get("retriever", {})
    retriever = RetrieverConfig(
        strategy=ret_raw.get("strategy", "sqlite_hybrid_rrf"),
        params={k: v for k, v in ret_raw.items() if k != "strategy"},
    )

    # Parse ranker config
    rnk_raw = raw.get("ranker", {})
    ranker = RankerConfig(
        strategy=rnk_raw.get("strategy", "passthrough"),
        model=rnk_raw.get("model"),
        params={k: v for k, v in rnk_raw.items() if k not in ("strategy", "model")},
    )

    return PipelineConfig(
        repos=repos,
        sync=sync,
        tokenizer=tokenizer,
        chunker=chunker,
        enrichments=enrichments,
        embedder=embedder,
        index=index,
        retriever=retriever,
        ranker=ranker,
        metadata_db=raw.get("metadata_db", "./data/codesearch_meta.db"),
    )


def validate_config(config: PipelineConfig) -> list[str]:
    """Validate a PipelineConfig. Returns list of warnings/errors."""
    from codesearch.chunkers import CHUNKER_REGISTRY
    from codesearch.embedders import EMBEDDER_REGISTRY
    from codesearch.enrichers import ENRICHMENT_REGISTRY
    from codesearch.index import INDEX_WRITER_REGISTRY
    from codesearch.tokenizers import TOKENIZER_REGISTRY

    issues: list[str] = []

    if config.tokenizer.strategy not in TOKENIZER_REGISTRY:
        issues.append(f"ERROR: Unknown tokenizer strategy: {config.tokenizer.strategy}")

    if config.chunker.strategy not in CHUNKER_REGISTRY:
        issues.append(f"ERROR: Unknown chunker strategy: {config.chunker.strategy}")

    for ec in config.enrichments:
        if ec.enrichment_type not in ENRICHMENT_REGISTRY:
            issues.append(f"ERROR: Unknown enrichment strategy: {ec.enrichment_type}")

    if config.embedder.model_id not in EMBEDDER_REGISTRY and "openai" not in EMBEDDER_REGISTRY:
        issues.append(f"ERROR: Unknown embedder model: {config.embedder.model_id}")

    if config.index.target not in INDEX_WRITER_REGISTRY:
        issues.append(f"ERROR: Unknown index writer: {config.index.target}")

    if not config.repos:
        issues.append("WARNING: No repos configured")

    # Tokenizer / embedding model pairing warning
    if config.tokenizer.strategy == "character_estimate":
        issues.append(
            "WARNING: character_estimate tokenizer is approximate — "
            "chunk token counts may differ from embedding model's counting"
        )

    return issues
