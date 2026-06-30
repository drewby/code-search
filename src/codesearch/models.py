"""Data models for the code search ingestion pipeline.

These dataclasses are the shared contract between pipeline stages.
Updated 2026-05-15: multi-enrichment, configurable tokenizer, stable chunk IDs.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone


# ---------------------------------------------------------------------------
# Repo sync models
# ---------------------------------------------------------------------------

@dataclass
class FileChange:
    repo_id: str
    file_path: str          # relative to repo root
    language: str            # detected from extension
    content: str | None      # None for deletions
    change_type: str         # "added" | "modified" | "deleted"
    commit_sha: str
    old_file_path: str | None = None  # populated for renames (decomposed to delete + add)


@dataclass
class Changeset:
    repo_id: str
    commit_sha: str          # the new HEAD after sync
    previous_sha: str | None  # the SHA we last indexed
    files: list[FileChange]
    sync_mode: str           # "full" | "incremental"


# ---------------------------------------------------------------------------
# Chunk models
# ---------------------------------------------------------------------------

@dataclass
class ChunkMetadata:
    parent_scope: str = ""       # e.g. "class UserService"
    node_type: str = ""          # e.g. "function_definition"
    imports: list[str] = field(default_factory=list)


@dataclass
class Chunk:
    """A single indexed code chunk — the atomic unit of search."""

    chunk_id: str         # SHA256(repo_id + file_path + content_hash + start_line)
    repo_id: str
    file_path: str
    language: str
    content: str
    start_line: int
    end_line: int
    token_count: int
    content_hash: str     # SHA256(content)
    metadata: ChunkMetadata = field(default_factory=ChunkMetadata)


def compute_content_hash(content: str) -> str:
    """SHA-256 of normalized chunk text (trimmed trailing whitespace, LF line endings)."""
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    normalized = "\n".join(line.rstrip() for line in normalized.split("\n"))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def compute_chunk_id(repo_id: str, file_path: str, content_hash: str, start_line: int) -> str:
    """Stable chunk ID: SHA256(repo_id + file_path + content_hash + start_line)."""
    raw = f"{repo_id}:{file_path}:{content_hash}:{start_line}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Enrichment models
# ---------------------------------------------------------------------------

@dataclass
class Enrichment:
    chunk_id: str
    enrichment_type: str     # "identity" | "summary" | "query_prediction" | "docstring"
    field_name: str          # vector field name in the index
    text: str
    language: str            # "en", "ja", "code", etc.
    model_id: str            # which LLM generated this (or "none" for identity/docstring)
    enrichment_version: str  # version string for cache invalidation
    cache_key: str           # SHA256(content_hash + enrichment_type + language + version)


@dataclass
class EnrichmentConfig:
    enrichment_type: str     # strategy ID
    field_name: str          # target vector field name
    language: str = "code"
    enabled: bool = True
    embedder: str | None = None  # optional override — if None, use pipeline default
    params: dict = field(default_factory=dict)


def compute_enrichment_cache_key(
    content_hash: str, enrichment_type: str, language: str, version: str
) -> str:
    raw = f"{content_hash}:{enrichment_type}:{language}:{version}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def compute_pipeline_config_hash(
    chunker_strategy: str,
    max_chunk_tokens: int,
    min_chunk_tokens: int,
    overlap_tokens: int,
    embedder_model_id: str,
    enrichment_types: list[str],
) -> str:
    """Hash of pipeline config that affects chunk identity and embeddings.

    If this hash matches what's stored in the DB, the chunk's embeddings
    are still valid — no need to re-embed.
    """
    raw = (
        f"{chunker_strategy}:{max_chunk_tokens}:{min_chunk_tokens}:{overlap_tokens}"
        f":{embedder_model_id}:{','.join(sorted(enrichment_types))}"
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Pipeline config models
# ---------------------------------------------------------------------------

@dataclass
class RepoConfig:
    repo_id: str
    url: str
    branch: str = "main"


@dataclass
class SyncConfig:
    repos_dir: str = "./data/repos"
    max_file_size_bytes: int = 1_000_000
    exclude_patterns: list[str] = field(default_factory=lambda: [
        "node_modules/", "vendor/", "__pycache__/", "dist/", ".git/",
    ])


@dataclass
class TokenizerConfig:
    strategy: str = "tiktoken_cl100k"
    params: dict = field(default_factory=dict)


@dataclass
class ChunkerConfig:
    strategy: str = "tree_sitter_function"
    max_chunk_tokens: int = 1000
    min_chunk_tokens: int = 50
    overlap_tokens: int = 100
    params: dict = field(default_factory=dict)


@dataclass
class EmbedderConfig:
    model_id: str = "text-embedding-3-small"
    api_key_env: str = "OPENAI_API_KEY"
    api_base: str | None = None
    api_base_env: str | None = None
    batch_size: int = 100
    max_retries: int = 3
    rpm: int = 500
    dimensions: int | None = None
    params: dict = field(default_factory=dict)


@dataclass
class IndexConfig:
    target: str = "sqlite"    # "sqlite" | "azure_ai_search"
    db_path: str = "./data/codesearch.db"
    search_service: str = ""
    index_name: str = ""
    api_key_env: str = ""
    params: dict = field(default_factory=dict)


@dataclass
class RetrieverConfig:
    strategy: str = "sqlite_hybrid_rrf"
    params: dict = field(default_factory=dict)


@dataclass
class RankerConfig:
    strategy: str = "passthrough"
    model: str | None = None
    params: dict = field(default_factory=dict)


@dataclass
class PipelineConfig:
    repos: list[RepoConfig] = field(default_factory=list)
    sync: SyncConfig = field(default_factory=SyncConfig)
    tokenizer: TokenizerConfig = field(default_factory=TokenizerConfig)
    chunker: ChunkerConfig = field(default_factory=ChunkerConfig)
    enrichments: list[EnrichmentConfig] = field(default_factory=lambda: [
        EnrichmentConfig(
            enrichment_type="identity",
            field_name="content_vector",
            language="code",
        ),
    ])
    embedder: EmbedderConfig = field(default_factory=EmbedderConfig)
    index: IndexConfig = field(default_factory=IndexConfig)
    retriever: RetrieverConfig = field(default_factory=RetrieverConfig)
    ranker: RankerConfig = field(default_factory=RankerConfig)
    metadata_db: str = "./data/codesearch_meta.db"


# ---------------------------------------------------------------------------
# Indexing run tracking
# ---------------------------------------------------------------------------

@dataclass
class IndexingRun:
    run_id: str
    started_at: datetime
    completed_at: datetime | None = None
    status: str = "running"  # "running" | "completed" | "failed"
    repos_processed: int = 0
    files_processed: int = 0
    chunks_created: int = 0
    embeddings_computed: int = 0
    embeddings_cached: int = 0
    errors: list[str] = field(default_factory=list)

    @classmethod
    def start(cls, config: PipelineConfig) -> IndexingRun:
        return cls(
            run_id=uuid.uuid4().hex[:12],
            started_at=datetime.now(timezone.utc),
        )

    def complete(self, status: str = "completed") -> None:
        self.completed_at = datetime.now(timezone.utc)
        self.status = status

    def to_summary(self) -> dict:
        duration = None
        if self.completed_at and self.started_at:
            duration = (self.completed_at - self.started_at).total_seconds()
        return {
            "run_id": self.run_id,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "status": self.status,
            "duration_seconds": duration,
            "repos_processed": self.repos_processed,
            "files_processed": self.files_processed,
            "chunks_created": self.chunks_created,
            "embeddings_computed": self.embeddings_computed,
            "embeddings_cached": self.embeddings_cached,
            "errors": self.errors,
        }
