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
