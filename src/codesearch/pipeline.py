"""Pipeline orchestrator — runs the full ingestion pipeline.

Same function serves CLI and UI mode via the EventSink protocol.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from codesearch.chunkers import CHUNKER_REGISTRY
from codesearch.embedders import EMBEDDER_REGISTRY
from codesearch.enrichers import ENRICHMENT_REGISTRY
from codesearch.index import INDEX_WRITER_REGISTRY
from codesearch.models import (
    EmbedderConfig,
    EnrichmentConfig,
    IndexingRun,
    PipelineConfig,
    compute_pipeline_config_hash,
)
from codesearch.sync.git_syncer import RepoSyncer
from codesearch.tokenizers import TOKENIZER_REGISTRY

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Event system
# ---------------------------------------------------------------------------

@dataclass
class PipelineEvent:
    """Base for all pipeline events."""
    event_type: str = ""


@dataclass
class StageStarted(PipelineEvent):
    event_type: str = "stage_started"
    stage: str = ""
    repo_id: str = ""


@dataclass
class StageProgress(PipelineEvent):
    event_type: str = "stage_progress"
    stage: str = ""
    repo_id: str = ""
    files_done: int = 0
    files_total: int = 0


@dataclass
class StageCompleted(PipelineEvent):
    event_type: str = "stage_completed"
    stage: str = ""
    repo_id: str = ""
    detail: dict | None = None


@dataclass
class FileProcessed(PipelineEvent):
    event_type: str = "file_processed"
    repo_id: str = ""
    file_path: str = ""
    action: str = ""
    chunks_created: int = 0


@dataclass
class ChunkCreated(PipelineEvent):
    event_type: str = "chunk_created"
    chunk_id: str = ""
    content_hash: str = ""


@dataclass
class EnrichmentCompleted(PipelineEvent):
    event_type: str = "enrichment_completed"
    chunk_id: str = ""
    enrichment_count: int = 0


@dataclass
class EmbeddingComputed(PipelineEvent):
    event_type: str = "embedding_computed"
    chunk_id: str = ""
    field_name: str = ""


@dataclass
class EmbeddingCached(PipelineEvent):
    event_type: str = "embedding_cached"
    chunk_id: str = ""
    field_name: str = ""


@dataclass
class ErrorEvent(PipelineEvent):
    event_type: str = "error"
    message: str = ""
    file_path: str = ""


@dataclass
class PipelineCompleted(PipelineEvent):
    event_type: str = "pipeline_completed"
    run_id: str = ""
    summary: dict | None = None


# ---------------------------------------------------------------------------
# EventSink protocol
# ---------------------------------------------------------------------------

class EventSink(Protocol):
    def emit(self, event: PipelineEvent) -> None: ...


class NullEventSink:
    """Discards all events."""
    def emit(self, event: PipelineEvent) -> None:
        pass


class CliEventSink:
    """Prints pipeline events to stderr for CLI usage."""

    def emit(self, event: PipelineEvent) -> None:
        match event:
            case StageStarted(stage=stage, repo_id=repo_id):
                log.info("[%s] %s started", repo_id, stage)
            case StageProgress(stage=stage, repo_id=repo_id, files_done=done, files_total=total):
                log.info("[%s] %s progress: %d/%d files", repo_id, stage, done, total)
            case StageCompleted(stage=stage, repo_id=repo_id, detail=detail):
                log.info("[%s] %s completed %s", repo_id, stage, detail or "")
            case FileProcessed(repo_id=repo_id, file_path=fp, action=action, chunks_created=n):
                log.info("[%s] %s → %s (%d chunks)", repo_id, fp, action, n)
            case ErrorEvent(message=msg, file_path=fp):
                log.error("Error processing %s: %s", fp, msg)
            case PipelineCompleted(run_id=run_id, summary=summary):
                log.info("Pipeline run %s completed: %s", run_id, summary)
            case _:
                pass


# ---------------------------------------------------------------------------
# EnrichmentPipeline — runs configured enrichment strategies per chunk
# ---------------------------------------------------------------------------

class EnrichmentPipeline:
    """Runs all configured enrichment strategies for a single chunk."""

    def __init__(self, configs: list[EnrichmentConfig]):
        from codesearch.models import Chunk, Enrichment

        self.strategies: list[tuple] = []
        for cfg in configs:
            if not cfg.enabled:
                continue
            strategy_cls = ENRICHMENT_REGISTRY.get(cfg.enrichment_type)
            if strategy_cls is None:
                log.warning("Unknown enrichment strategy: %s", cfg.enrichment_type)
                continue
            params = {
                "field_name": cfg.field_name,
                "language": cfg.language,
                **cfg.params,
            }
            strategy = strategy_cls(params)
            self.strategies.append((strategy, params))

    def enrich(self, chunk) -> list:
        from codesearch.models import Enrichment

        enrichments: list[Enrichment] = []
        for strategy, config in self.strategies:
            try:
                enrichment = strategy.enrich(chunk, config)
                enrichments.append(enrichment)
            except Exception as e:
                log.warning("Enrichment %s failed for chunk %s: %s",
                            strategy.strategy_id, chunk.chunk_id, e)
        return enrichments


# ---------------------------------------------------------------------------
# Pipeline orchestrator
# ---------------------------------------------------------------------------

def run_pipeline(
    config: PipelineConfig,
    incremental: bool = True,
    event_sink: EventSink | None = None,
    metadata_db=None,
) -> IndexingRun:
    """Run the full ingestion pipeline: sync → chunk → enrich → embed → write."""
    sink = event_sink or NullEventSink()

    # Initialize strategies from registries
    syncer = RepoSyncer(config.sync)

    tokenizer_cls = TOKENIZER_REGISTRY.get(config.tokenizer.strategy)
    if tokenizer_cls is None:
        raise ValueError(f"Unknown tokenizer strategy: {config.tokenizer.strategy}")
    tokenizer = tokenizer_cls(config.tokenizer.params)

    chunker_config = {
        "max_chunk_tokens": config.chunker.max_chunk_tokens,
        "min_chunk_tokens": config.chunker.min_chunk_tokens,
        "overlap_tokens": config.chunker.overlap_tokens,
        **config.chunker.params,
    }
    chunker_cls = CHUNKER_REGISTRY.get(config.chunker.strategy)
    if chunker_cls is None:
        raise ValueError(f"Unknown chunker strategy: {config.chunker.strategy}")

    enricher = EnrichmentPipeline(config.enrichments)

    # Build a lazy embedder resolver: per-enrichment override or pipeline default.
    # Only instantiate each embedder once (keyed by model_id).
    _embedder_cache: dict[str, object] = {}

    def _get_embedder(model_id: str):
        if model_id not in _embedder_cache:
            cls = EMBEDDER_REGISTRY.get(model_id) or EMBEDDER_REGISTRY.get("openai")
            if cls is None:
                raise ValueError(f"Unknown embedder: {model_id}")
            emb_cfg = EmbedderConfig(model_id=model_id, **{
                k: v for k, v in {
                    "api_key_env": config.embedder.api_key_env,
                    "api_base": config.embedder.api_base,
                    "api_base_env": config.embedder.api_base_env,
                    "batch_size": config.embedder.batch_size,
                    "max_retries": config.embedder.max_retries,
                    "rpm": config.embedder.rpm,
                    "dimensions": config.embedder.dimensions,
                }.items() if v is not None
            })
            _embedder_cache[model_id] = cls(emb_cfg)
        return _embedder_cache[model_id]

    default_embedder_id = config.embedder.model_id

    # Map enrichment field_name → embedder model_id for per-enrichment overrides
    _enrichment_embedder_map: dict[str, str] = {}
    for ecfg in config.enrichments:
        if ecfg.enabled and ecfg.embedder:
            _enrichment_embedder_map[ecfg.field_name] = ecfg.embedder

    writer_cls = INDEX_WRITER_REGISTRY.get(config.index.target)
    if writer_cls is None:
        raise ValueError(f"Unknown index writer: {config.index.target}")
    writer = writer_cls(config.index)

    # Compute a config hash for embedding dedup — if the config hasn't changed
    # and the chunk content is the same, we skip re-embedding entirely.
    pipeline_config_hash = compute_pipeline_config_hash(
        chunker_strategy=config.chunker.strategy,
        max_chunk_tokens=config.chunker.max_chunk_tokens,
        min_chunk_tokens=config.chunker.min_chunk_tokens,
        overlap_tokens=config.chunker.overlap_tokens,
        embedder_model_id=config.embedder.model_id,
        enrichment_types=[e.enrichment_type for e in config.enrichments if e.enabled],
    )
    # Pass config hash to writer for storage
    if hasattr(writer, "_config_hash"):
        writer._config_hash = pipeline_config_hash

    run = IndexingRun.start(config)

    try:
        for repo in config.repos:
            # Per-repo chunker (needs repo_id for chunk_id computation)
            repo_chunker_config = {**chunker_config, "repo_id": repo.repo_id}
            chunker = chunker_cls(repo_chunker_config, tokenizer)

            sink.emit(StageStarted(stage="repo_sync", repo_id=repo.repo_id))
            try:
                changeset = syncer.sync(repo, incremental=incremental)
            except Exception as e:
                sink.emit(ErrorEvent(message=str(e)))
                run.errors.append(f"Sync failed for {repo.repo_id}: {e}")
                continue

            sink.emit(StageCompleted(
                stage="repo_sync", repo_id=repo.repo_id,
                detail={"files_changed": len(changeset.files)},
            ))

            sink.emit(StageStarted(stage="chunking", repo_id=repo.repo_id))

            for i, file_change in enumerate(changeset.files):
                if file_change.change_type == "deleted":
                    writer.delete_by_file(repo.repo_id, file_change.file_path)
                    sink.emit(FileProcessed(
                        repo_id=repo.repo_id, file_path=file_change.file_path,
                        action="deleted",
                    ))
                    run.files_processed += 1
                    continue

                if file_change.content is None:
                    continue

                try:
                    chunks = chunker.chunk(
                        file_change.file_path,
                        file_change.content,
                        file_change.language,
                    )
                except Exception as e:
                    sink.emit(ErrorEvent(
                        message=str(e), file_path=file_change.file_path,
                    ))
                    run.errors.append(f"Chunking failed for {file_change.file_path}: {e}")
                    continue

                # Delete old chunks for modified files before inserting new ones
                if file_change.change_type == "modified":
                    writer.delete_by_file(repo.repo_id, file_change.file_path)

                sink.emit(FileProcessed(
                    repo_id=repo.repo_id, file_path=file_change.file_path,
                    action="chunked", chunks_created=len(chunks),
                ))

                for chunk_idx, chunk in enumerate(chunks):
                    # Config-hash dedup: skip if chunk exists with same config
                    if hasattr(writer, 'chunk_exists_with_config') and \
                       writer.chunk_exists_with_config(chunk.chunk_id, pipeline_config_hash):
                        sink.emit(EmbeddingCached(
                            chunk_id=chunk.chunk_id, field_name="*",
                        ))
                        run.embeddings_cached += 1
                        continue

                    sink.emit(ChunkCreated(
                        chunk_id=chunk.chunk_id, content_hash=chunk.content_hash,
                    ))

                    # Progress logging
                    total_done = run.chunks_created + run.embeddings_cached + 1
                    if total_done % 50 == 0 or total_done == 1:
                        log.info("Progress: %d chunks processed (%d new, %d cached)",
                                 total_done, run.chunks_created, run.embeddings_cached)

                    # 1:N enrichments per chunk
                    enrichments = enricher.enrich(chunk)
                    sink.emit(EnrichmentCompleted(
                        chunk_id=chunk.chunk_id, enrichment_count=len(enrichments),
                    ))

                    # Each enrichment gets its own embedding
                    vectors: dict[str, list[float]] = {}
                    for enrichment in enrichments:
                        try:
                            emb_id = _enrichment_embedder_map.get(
                                enrichment.field_name, default_embedder_id,
                            )
                            embedder = _get_embedder(emb_id)
                            vector = embedder.embed_single(
                                enrichment.text, enrichment.cache_key,
                            )
                            vectors[enrichment.field_name] = vector

                            if embedder.last_was_cached:
                                sink.emit(EmbeddingCached(
                                    chunk_id=chunk.chunk_id,
                                    field_name=enrichment.field_name,
                                ))
                                run.embeddings_cached += 1
                            else:
                                sink.emit(EmbeddingComputed(
                                    chunk_id=chunk.chunk_id,
                                    field_name=enrichment.field_name,
                                ))
                                run.embeddings_computed += 1
                        except RuntimeError:
                            # Fatal config/auth errors — fail the entire run
                            raise
                        except Exception as e:
                            sink.emit(ErrorEvent(
                                message=f"Embedding failed: {e}",
                                file_path=chunk.file_path,
                            ))
                            run.errors.append(
                                f"Embedding failed for chunk {chunk.chunk_id}: {e}"
                            )

                    writer.add(chunk, enrichments, vectors)
                    run.chunks_created += 1

                run.files_processed += 1
                sink.emit(StageProgress(
                    stage="chunking", repo_id=repo.repo_id,
                    files_done=i + 1, files_total=len(changeset.files),
                ))

            sink.emit(StageCompleted(stage="chunking", repo_id=repo.repo_id))

            writer.flush()
            syncer.update_last_indexed_sha(repo, changeset.commit_sha)
            sink.emit(StageCompleted(
                stage="index_write", repo_id=repo.repo_id,
                detail={"docs_written": writer.metrics.docs_written},
            ))

            run.repos_processed += 1

        run.complete()
    except Exception as e:
        run.complete(status="failed")
        run.errors.append(str(e))
        raise
    finally:
        try:
            writer.close()
        except Exception:
            pass

    sink.emit(PipelineCompleted(run_id=run.run_id, summary=run.to_summary()))

    # Persist run to metadata DB (works for both CLI and server)
    if metadata_db is not None:
        try:
            metadata_db.record_indexing_run(run.to_summary())
        except Exception as e:
            log.warning("Failed to persist indexing run: %s", e)

    return run
