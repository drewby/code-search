# Parker — History

## Project Context

**Project:** code-search — A code search system with embedding pipelines, vector search, hybrid retrieval, and Azure infrastructure.
**User:** Drew Robbins
**Role:** Data / ML Pipeline Engineer — ingestion pipeline, tree-sitter chunking, embeddings, incremental indexing

## Learnings

### 2026-05-12 — Ingestion Pipeline Design

- Created `docs/plan/ingestion-pipeline.md` — comprehensive design covering all five pipeline stages: Repo Sync → Chunker → Summarizer → Embedder → Index Writer.
- Key architecture decisions:
  - **Synchronous single-process pipeline for MVP.** No async, no queues, no workers. CLI-triggered runs only.
  - **Content-hash is the universal cache key.** SHA-256 of chunk text drives both embedding cache (`chunk_cache` table) and summary cache (`summary_cache` table). Two identical chunks across any repo/file share the same cache entry.
  - **Renames decomposed to delete + add.** Simplifies downstream logic — no rename-aware code needed in chunker, embedder, or writer.
  - **BYTEA for embedding cache, not pgvector VECTOR.** Cache is key-value lookup only, no similarity search. Avoids pgvector dependency on the metadata DB.
  - **Batch embedding with cache partitioning.** Split batch into cached/uncached groups before API call to minimize API costs while keeping batch efficiency.
  - **Force push detection via git merge-base.** If no common ancestor exists between old and new SHA, fall back to full re-index.
  - **tree-sitter-languages package for pre-compiled grammars.** Avoids build toolchain dependency for grammar compilation.
  - **Small sibling merging + oversized node splitting.** Handles the two failure modes of one-function-one-chunk: tiny utilities and massive functions.
- Key file paths:
  - Design doc: `docs/plan/ingestion-pipeline.md`
  - Architecture: `docs/plan/architecture.md` (Ripley's — interfaces, strategy pattern, ADRs)
  - Roadmap: `docs/plan/roadmap.md` (Dallas's — sprint plan, dependencies)
  - PRD: `docs/prd-code-search-mvp.md` (sections 5.1–5.5 are my domain)
- Dependencies identified: need Brett's Azure resources (AI Search, PostgreSQL, OpenAI) by Week 2, Kane's index schema by Week 2, Lambert's PostgreSQL migrations by Week 2.

### 2026-05-13 — Interactive Pipeline Mode, Dual Index, Local-Only Mode

- Updated `docs/plan/ingestion-pipeline.md` with six major additions requested by Drew:
  1. **Interactive pipeline mode:** Same `run_pipeline()` function serves both CLI and web UI. Introduced `EventSink` protocol — CLI gets `CliEventSink` (terminal progress), UI gets `WebSocketEventSink`/`AsyncEventSink` (SSE streaming). No separate codepaths.
  2. **Pipeline event system:** Defined structured event types (`StageStarted`, `StageProgress`, `StageCompleted`, `FileProcessed`, `ChunkCreated`, `EmbeddingComputed`, `EmbeddingCached`, `ErrorEvent`, `PipelineCompleted`). Events feed both CLI progress output and UI visualization.
  3. **Dual IndexWriter:** `IndexWriterStrategy` protocol with two implementations — `AzureSearchIndexWriter` (existing) and `SQLiteIndexWriter` (new). Registered in `INDEX_WRITER_REGISTRY`, selected via config.
  4. **Local-only mode:** All PostgreSQL tables replicated in SQLite schema. Single `codesearch.db` file holds repos, chunk_cache, summary_cache, indexing_runs, chunks (search index), and eval tables. FTS5 for BM25 text search, brute-force cosine for vector search.
  5. **Pipeline config via UI:** `GET /api/pipeline/strategies` returns available strategies with JSON Schema for config fields. UI renders dynamic forms. Config interchangeable between YAML and UI — same `PipelineConfig` dataclass.
  6. **Shared pipeline code principle:** Explicit — no "local pipeline" vs "Azure pipeline." Same orchestrator, different writer implementations and event sinks.
- Key design decisions:
  - **EventSink as constructor parameter, not global state.** Pipeline orchestrator receives sink via parameter injection, keeping it testable.
  - **SQLite vectors stored as BLOB (struct-packed floats).** Same pattern as PostgreSQL BYTEA — no dependency on sqlite-vss or similar extensions.
  - **FTS5 with triggers for automatic sync.** Keeps FTS index in sync with chunks table without manual intervention.
  - **Brute-force cosine similarity is acceptable for local mode.** O(n) scan is fine for <100K chunks. Not for production — that's Azure AI Search.
  - **MetadataStore protocol abstracts PostgreSQL vs SQLite.** Pipeline code never touches database directly — goes through protocol methods.
  - **Config schema per strategy class.** Each strategy exposes `config_schema()` classmethod returning JSON Schema. UI renders forms dynamically.

### 2026-05-15 — Multi-Enrichment Pipeline & Configurable Tokenizer

- Updated `docs/plan/ingestion-pipeline.md` with two major design changes:
  1. **1:N enrichments per chunk:** Replaced single `Summary` per chunk with `List[Enrichment]`. Each enrichment (identity, llm_summary, query_prediction, docstring_extract) is independently embeddable into its own vector field. `EnrichmentPipeline` orchestrates multiple `EnrichmentStrategy` implementations.
  2. **Configurable tokenizer:** `TokenizerStrategy` protocol with four implementations (tiktoken_cl100k, tiktoken_o200k, sentencepiece, character_estimate). Injected into chunker at construction. Eliminates hardcoded tiktoken dependency.
- Key design changes:
  - **`SUMMARIZER_REGISTRY` replaced by `ENRICHMENT_REGISTRY`.** Same strategy pattern (ADR-003), more general.
  - **Cache key now includes enrichment type + language.** `SHA256(content_hash + type + language + version)` instead of `(content_hash, prompt_version)`. Adding Japanese summaries doesn't invalidate English summary cache.
  - **`summary_cache` table replaced by `enrichment_cache` table.** Different PK, richer schema.
  - **IndexWriter `add()` signature changed.** Now takes `(chunk, enrichments, vectors)` instead of `(chunk, summary, content_vector, summary_vector)`. Vector field names are enrichment-driven.
  - **`embed_target` config deprecated** in favor of enrichment config list. Backward compat mapping provided.
  - **HyDE query predictions** added as enrichment type. LLM generates hypothetical queries for each chunk.
- Decision record: `.squad/decisions/inbox/parker-enrichment-tokenizer.md`

### 2026-05-15 — Chunk ID Stability, Tokenizer Validation, Vector Field Sizing

- Updated `docs/plan/ingestion-pipeline.md` with three targeted fixes:
  1. **Chunk ID formula changed:** From `SHA256(repo_id + file_path + chunk_index)` to `SHA256(repo_id + file_path + content_hash + start_line)`. Ordinal index was unstable — adding a function shifted all indices below, orphaning eval judgments.
  2. **Tokenizer/embedding model validation warning:** `codesearch config validate` warns when chunker tokenizer and embedding model use different token counting. Warning, not error.
  3. **Vector field sizing table (Section 4.9):** ~6KB/chunk (identity only, ~330K chunks on Basic tier) to ~36KB+/chunk (all enrichments × 2 languages, ~55K chunks). Guidance: most experiments need only code + one summary language.
- Decision records merged to `.squad/decisions.md` by Scribe.

### 2026-05-15 — Per-Enrichment Embedder Selection

- Added optional `embedder` field to `EnrichmentConfig` in `models.py`. If `None`, pipeline uses the default embedder.
- Updated `pipeline.py` orchestrator: replaced single embedder with a lazy embedder resolver. `_get_embedder()` creates instances on demand, keyed by `model_id`, sharing config from the pipeline-level embedder (api_key, batch_size, etc.). `_enrichment_embedder_map` maps field_name → override model_id.
- Updated `config.py` to parse the new `embedder` field from YAML enrichment configs.
- Updated `configs/local-default.yaml` with commented-out example of per-enrichment embedder override.
- Updated `docs/plan/ingestion-pipeline.md` Section 4: added `embedder` field to `EnrichmentConfig` dataclass, added commented override examples to Section 4.8 YAML, added explanation note.
- Fully backward compatible — existing configs with no `embedder` per enrichment work unchanged.
- Decision record: `.squad/decisions/inbox/parker-per-enrichment-embedder.md`

### 2026-05-25 — Full Click Repo Re-Index for Eval Coverage

- **Problem:** Only 10 of 17 Python source files were indexed (370 chunks). Missing files included `decorators.py`, `testing.py`, `__init__.py`, `parser.py`, `globals.py`, `_textwrap.py`, `_utils.py`, `_winconsole.py`. Several eval queries (e.g., Q033 targeting `decorators.py`) failed because their target files weren't in the index.
- **Root cause:** The previous index was created by a pipeline run that was accidentally killed mid-execution (piped through `head -80` which terminated the process after 80 lines of output). The pipeline processed files in `rglob` order — non-Python files first, then Python files alphabetically. The first ~10 Python files made it, the rest were never reached.
- **Fix:** Deleted `data/smoke-test.db` for a clean slate, then ran `run_pipeline(config, incremental=False)` which re-cloned the repo and did a full scan + chunk + embed + write cycle.
- **Result:** 33 files indexed, 482 chunks, 0 errors. All 17 Python source files from `src/click/` are now in the index, including all critical files:
  - `src/click/decorators.py`: 14 chunks
  - `src/click/__init__.py`: 2 chunks
  - `src/click/testing.py`: 30 chunks
  - `src/click/core.py`: 124 chunks (largest file)
  - Plus `parser.py` (22), `globals.py` (3), `_textwrap.py` (6), `_utils.py` (3), `_winconsole.py` (18)
- **Pipeline note:** The `--full` flag (incremental=False) deletes and re-clones the repo via `shutil.rmtree`, but does NOT clear old chunks from the DB. If the DB already has stale chunks, you'll get duplicates. Always delete the DB file before a `--full` re-index to avoid this.
- **Auth:** Azure AD via `DefaultAzureCredential` (AzureCliCredential) works in the devcontainer. The `AZURE_OPENAI_API_KEY` env var is empty but not needed when `az login` is active.
- **Performance:** Full re-index took ~64 seconds for 482 chunks (33 files). Rate-limited at ~500 RPM to Azure OpenAI.
