# Lambert — History

## Project Context

**Project:** code-search — A code search system with embedding pipelines, vector search, hybrid retrieval, and Azure infrastructure.
**User:** Drew Robbins
**Role:** Backend / API Engineer — auth, tenant isolation, permission filtering, query API, onboarding flow

## Learnings

### 2026-05-12 — API & Backend Design Document

- Created `docs/plan/api-backend.md` covering full MVP API surface, CLI backend, metadata DB schema, and repo onboarding.
- **Key architecture decision:** MVP has NO auth, NO multi-tenancy, NO permissions. PRD Section 2 is explicit. Post-MVP auth notes in Section 8 of the design doc.
- **API framework:** FastAPI + Uvicorn, per Ripley's ADR-001. FastAPI serves both API routes (`/api/*`) and the React frontend (static files). Single process via `codesearch serve`.
- **CLI framework:** Click. All pipeline operations are CLI-first. The web API wraps the same pipeline functions but does not replace the CLI.
- **DB schema:** 7 tables — `repos`, `indexing_runs`, `chunk_cache`, `summary_cache`, `eval_runs`, `eval_judgments`, `query_history`. I own `query_history` and `eval_judgments`; others are shared with Parker/Kane.
- **Migration strategy:** Numbered SQL files with a minimal runner. No Alembic for the MVP — 7 tables doesn't justify the overhead.
- **Key dependency:** I call Kane's `Retriever.retrieve()` and `Ranker.rank()` from the query API. I need exact function signatures and the list of valid strategy IDs.
- **Key dependency:** I call Parker's `run_pipeline()` from the CLI. I need it as a callable Python module with progress reporting.
- **Eval runs are synchronous** for the MVP — the API blocks until the eval completes. 100–200 queries takes seconds/minutes, not hours.
- **Relevance feedback** flows: UI → `POST /api/feedback` → `eval_judgments` table → export utility → eval dataset JSON.
- **Key file:** `docs/plan/api-backend.md`

### 2026-05-13 — Dual Storage Backend & Pipeline Control API

- Updated `docs/plan/api-backend.md` with four major new sections (10–13) per Drew's request.
- **Dual backend architecture:** Added `IndexBackend` protocol abstraction. Both Azure AI Search and SQLite+sqlite-vec implement the same interface. Backend selected via config (`index.backend`), auto-detected at startup, or overridden per-request via `strategy.backend` on the query API.
- **SQLite schema:** Full schema for local mode — `chunks` table with FTS5 virtual table for BM25 and `vec0` virtual tables for vector search. All PostgreSQL metadata tables (repos, indexing_runs, caches, eval, query_history) ported to SQLite equivalents.
- **Pipeline control API:** Four new endpoints — `POST /api/pipeline/run` (trigger), `GET /api/pipeline/status` (progress), `GET /api/pipeline/stages` (strategy listing), `GET /api/pipeline/events` (SSE stream). Chose SSE over WebSocket for simplicity — unidirectional updates only.
- **Local mode:** `codesearch serve` runs fully self-contained with no Azure or PostgreSQL dependencies. Auto-detects available backends. Single SQLite file stores everything.
- **Shared API contract:** `POST /api/query` returns identical response shape regardless of backend. Added `strategy.backend` field to `StrategyOverride` model and `backend` field to response metadata.
- **New endpoint:** `GET /api/config/backends` — returns available backends with connection status and capabilities.
- **Key design decisions:** WAL mode for SQLite concurrent access, in-memory event bus for SSE (single-process MVP), application-level RRF merge for SQLite hybrid search, FTS5 for BM25 instead of custom tokenization.
- **Updated timeline:** W2 adds SQLite schema, W4 adds backend abstraction + config endpoint, W5 adds sqlite-vec backend, W7 adds pipeline control API.

### 2026-05-15 — Phase 1 Implementation: API Spec, DB, CLI, Server

- **OpenAPI spec** (`docs/plan/api-spec.yaml`): Full OpenAPI 3.1 spec covering 12 endpoints — search, search/compare, chunk detail, chunk context, pipeline run/strategies/runs, eval run/results, feedback, stats, health. Used GET params for search (browser-friendly) instead of POST body from the design doc. A/B comparison endpoint takes two config sets as query params.
- **PostgreSQL MetadataStore** (`src/codesearch/db.py`): Full implementation with `MetadataStore` protocol (runtime-checkable). 7 tables via `CREATE TABLE IF NOT EXISTS` (no migration files needed for auto-setup). Replaced `summary_cache` with `enrichment_cache` per Parker's updated pipeline doc (1:N enrichments per chunk). Connection pooling via `psycopg_pool` for server mode, single connection for CLI. All queries parameterized — zero f-string interpolation of user input.
- **CLI commands** (`src/codesearch/cli_extra.py`): Five commands — `eval`, `query`, `serve`, `stats`, `config validate`. Designed as a separate module with `register_commands()` to avoid merge conflicts with Parker's cli.py. `_get_db()` helper auto-detects PostgreSQL vs SQLite from config.
- **FastAPI server** (`src/codesearch/server/`): Four files — `app.py` (factory + lifespan), `routes.py` (search, chunk, feedback, history), `pipeline_routes.py` (SSE streaming + background thread), `eval_routes.py` (synchronous eval trigger + listing). Pipeline runs use `threading.Thread` + `deque` event buffer for SSE streaming. 409 Conflict on concurrent pipeline runs (single-run lock).
- **Key decisions:**
  - GET for search instead of POST — simpler for browser testing and curl usage. POST body was overengineered for our query complexity.
  - `enrichment_cache` replaces `summary_cache` to match Parker's multi-enrichment pipeline update.
  - Embedding vectors stored as BYTEA in PostgreSQL (not pgvector) — we only cache raw bytes, not query them by similarity. Search happens in Azure AI Search or SQLite.
  - SSE event sink bridges Parker's `EventSink` protocol to HTTP streaming. In-memory `deque` buffer, no Redis/queue needed for single-process MVP.
  - Server gracefully degrades: if retriever/ranker modules aren't available yet, health endpoint still works, pipeline/eval endpoints return 503.
- **Dependencies on Parker:** `codesearch.config.load_config()`, `codesearch.pipeline.run_pipeline()`, `codesearch.local_db.SQLiteMetadataStore`
- **Dependencies on Kane:** `codesearch.search.create_retriever()`, `codesearch.search.create_ranker()`, `codesearch.eval.EvalHarness`

### 2026-06-29 — Data Explorer Facets Endpoint & node_type Filter

- Added `GET /api/chunks/facets` endpoint returning distinct `repos`, `languages`, and `node_types` for frontend dropdown filters.
- Added `node_type` query parameter to `GET /api/chunks` — exact match filter, same pattern as `language`.
- Facets endpoint registered *before* `/chunks/{chunk_id}` to avoid FastAPI path conflicts (specific routes before parameterized).
- `FacetsResponse` Pydantic model added. `node_types` excludes NULL values per requirement.
- All queries use parameterized placeholders — no injection risk.
