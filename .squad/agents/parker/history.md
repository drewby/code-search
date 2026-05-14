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
