# Code Search MVP — Decisions Overview

**Author:** Ripley (Dev Lead / Architect)
**Date:** 2026-05-12
**Status:** Consolidated reference — all plan documents synthesized
**PRD:** [docs/prd-code-search-mvp.md](../prd-code-search-mvp.md)

---

## Executive Summary

The code-search MVP is a research and experimentation platform that indexes public GitHub repositories, chunks code using AST-aware strategies, generates natural language summaries, computes embeddings, stores everything in Azure AI Search, and exposes a hybrid retrieval pipeline with a human-facing query interface and an automated evaluation harness.

The system is **not production software.** Every pipeline stage is designed to be swapped, measured, and compared. The team proves retrieval quality first (Phase 1–2), then builds the API and UI (Phase 3), then scales and polishes (Phase 4). A 10-week phased roadmap governs delivery.

The technical approach: Python 3.12+ for all pipeline code, Azure AI Search for hybrid retrieval (BM25 + vector + RRF), PostgreSQL for metadata and caching, FastAPI for the query API, React + Vite for the frontend. Infrastructure deploys via Bicep as the very first step (Step 0), unblocking the entire team before any application code is written.

---

## Architecture Decisions

| # | Decision | What | Why | Impacts |
|---|----------|------|-----|---------|
| ADR-001 | **Python 3.12+ as primary language** | All pipeline, CLI, eval harness, and API code in Python. React for frontend only. | tree-sitter has first-class Python bindings. All embedding SDKs (OpenAI, Voyage, Jina) are Python-first. Eval metrics need numpy/scipy. The experiment-platform pattern maps naturally to Python. | Everyone: single language for backend. Ash: React is separate. |
| ADR-002 | **Azure AI Search as vector store** | All search operations go through Azure AI Search. pgvector used only for embedding cache lookups in PostgreSQL. | Native hybrid search with built-in RRF is the killer feature. Reimplementing RRF correctly in PostgreSQL would cost weeks. | Kane: builds retrieval against AI Search SDK. Parker: index writer targets AI Search. Brett: provisions AI Search Basic tier. |
| ADR-003 | **Strategy pattern via Protocol + dict registry** | Every swappable stage (Chunker, Summarizer, Embedder, Retriever, Ranker) implements a Python Protocol. Strategies registered in a plain dict. YAML config names a `strategy_id`. | No DI framework overhead. A dict and a factory function is all we need. Swap a strategy by changing one line in YAML config. | Parker, Kane: implement strategy interfaces. Lambert: CLI resolves strategies from config. |
| ADR-004 | **Incremental indexing via content hashing** | Three-layer dedup: git-diff at file level, content-hash at chunk level for embedding reuse, content-hash + prompt-version at summary level. | Zero API calls for unchanged code. Embeddings and summaries are the most expensive operations — never recompute what hasn't changed. | Parker: implements caching. Kane: aware that content_hash is shared cache key. |

### Additional Architecture Choices

- **Synchronous, single-process CLI pipeline.** No microservices, no message queues, no async job frameworks for MVP. A developer runs `codesearch index` and waits. If it fails midway, re-run — caching makes it cheap.
- **Configuration via single YAML file** with environment variable interpolation. Secrets never in config files. Every run stores a frozen config snapshot in PostgreSQL for reproducibility.
- **CLI commands:** `sync`, `index`, `eval`, `query`, `serve`, `stats`, `config validate`, `cache clear`. The CLI calls pipeline functions directly — it does NOT go through the web API.

---

## Infrastructure Decisions

| Decision | What | Why | Impacts |
|----------|------|-----|---------|
| **AI Search Basic tier** | 15 indexes, 2 GB, ~$75/month | Kane's A/B experimentation workflow requires multiple simultaneous indexes (e.g., `code-search-voyage35-treesitter` vs `code-search-openai-fixed`). Free tier's 3-index limit is too restrictive. | Brett: deploys Basic. Kane: can run shadow indexing. |
| **PostgreSQL Burstable B1ms** | 1 vCore, 2 GB RAM, 32 GB storage, ~$13/month | Metadata-only workload (repos, caches, eval results). Not used for search. Can be stopped when not in use. | Brett: deploys and manages. Lambert: runs schema migrations. |
| **Blob Storage Standard LRS** | Locally-redundant, negligible cost | Stores git clones and eval datasets — all reproducible data. No geo-redundancy needed. | Parker: stores repo clones. Kane: stores eval datasets. |
| **Key Vault with RBAC** | `enableRbacAuthorization: true`, Standard tier | All secrets (PostgreSQL connection string, AI Search admin key, Storage key) auto-stored at deploy time. Team retrieves from Key Vault, never from env vars in plain text. | Everyone: secrets access pattern. |
| **Log Analytics + Application Insights** | Provisioned from Day 1 | Telemetry instrumented from first line of code. 5 GB/month free tier sufficient for MVP. | Brett: monitoring foundation. Lambert: App Insights in API. |
| **Estimated MVP cost: ~$70–90/month** | Within PRD target of $50–150/month | AI Search Basic dominates. PostgreSQL can be stopped to save ~$13/month. | Dallas: budget tracking. |
| **Public endpoints (MVP only)** | No VNet, no private endpoints | Acceptable for non-production research platform on public repos. Key Vault and PostgreSQL firewalls restrict to Azure services + developer IPs. | Future: VNet for production. |

---

## Search & Retrieval Decisions

| Decision | What | Why | Impacts |
|----------|------|-----|---------|
| **Hybrid search: BM25 + vector + RRF** | Default retriever is `hybrid_rrf` — fuses BM25 text search and vector ANN search via Reciprocal Rank Fusion | RRF is rank-based (not score-based), avoids fragile score normalization. Azure AI Search implements it natively. IR literature shows RRF is competitive with learned fusion. | Kane: implements. Parker: indexes both text and vectors. |
| **RRF k=60 default** | Start with k=60 (Azure default, Cormack et al. original). Test k ∈ {10, 20, 30, 40, 60, 80, 100}. | Higher k = more democratic ranking. Sensitivity expected to be low (0.01–0.03 MRR). Confirm via eval. | Kane: tunes after first eval runs. |
| **Two-vector-field index** | Separate `content_vector` and `summary_vector` fields in AI Search | Allows testing whether summary embeddings add retrieval value beyond code embeddings. Three-way RRF (BM25 + content + summary) is a measurable experiment. | Parker: generates both vectors. Kane: tests `hybrid_rrf` vs `hybrid_rrf_summary`. |
| **BM25 field weighting** | `file_path` at 2.0x, `summary` at 1.5x, `content` at 1.0x baseline | Path matches are high-signal for navigational queries. Summaries bridge the vocabulary gap for conceptual queries. Tunable via eval. | Kane: implements scoring profile. |
| **Reranking stages** | `passthrough` → `cross_encoder` → `azure_semantic` → `llm_rerank` (post-MVP) | Cross-encoder (`ms-marco-MiniLM-L-6-v2`) is the standard; even out-of-domain, it typically improves NDCG by 5–15%. Azure semantic ranker requires Standard tier (cost decision). | Kane: implements. Brett: Standard tier needed only if azure_semantic is tested. |
| **Eval dataset is a hard gate** | 100+ query-result pairs MUST exist before ANY model comparison | Without ground truth, comparisons are vibes, not data. Kane owns this, Week 1 deadline. | Kane: owns dataset creation. Everyone: blocked on model comparison until dataset exists. |
| **12-comparison eval plan** | Systematic testing of embedding models, chunking strategies, summary impact, RRF configurations, reranking approaches | Each comparison isolates one variable. Results drive the recommended pipeline configuration. | Kane: runs all comparisons. Parker: provides pipeline variants. |

---

## Ingestion Pipeline Decisions

| Decision | What | Why | Impacts |
|----------|------|-----|---------|
| **Synchronous pipeline, in-memory data flow** | Stages pass data in-memory. No intermediate files, no queues. | Simplest possible orchestration for MVP. If it fails, re-run — caching makes it safe and cheap. | Parker: implements. |
| **Shallow clone for repo sync** | `git clone --depth 1 --single-branch`. Incremental via `git diff --name-status`. | Minimizes disk and time. Only current tree needed, not full history. | Parker: implements. |
| **Renames decomposed as delete + add** | Git renames emit two records: delete old path, add new path. | Simplifies downstream pipeline — no rename concept needed. Brief chunk disappearance during batch indexing is acceptable for MVP. | Kane: aware of brief gaps during reindexing. |
| **tree-sitter function-level chunking as default** | `tree_sitter_function` strategy: one chunk per function/method, merge small siblings, split oversized nodes. | AST-aware chunks are semantically meaningful. Fixed-size exists as baseline comparison. Hybrid strategy falls back to fixed-size for unsupported languages. | Parker: implements all strategies. Kane: evaluates chunking impact on retrieval quality. |
| **Embedding cache uses BYTEA, not pgvector** | `chunk_cache` table stores vectors as serialized bytes for key-value lookup only. | No similarity search needed on cache — just `(content_hash, model_id)` lookups. Removes pgvector extension dependency from PostgreSQL. | Brett: no pgvector needed. Lambert: simpler schema migration. |
| **Summary prompt versioning** | Cache key includes `prompt_version`. Prompt change = all summaries invalidated. | Ensures summary consistency. Team must be deliberate about prompt changes during experiments. | Kane: factor prompt version into eval experiment planning. |
| **Delete-all-then-reinsert on file modification** | When a file changes, all old chunks for that file are deleted before new ones are inserted. | Chunk boundaries may shift after edits. Simpler than diffing chunks. Brief search gap acceptable for batch CLI runs. | Kane: brief gaps during reindexing are expected. |

---

## API & Backend Decisions

| Decision | What | Why | Impacts |
|----------|------|-----|---------|
| **No auth for MVP** | All API endpoints are open. No tokens, no tenant headers, no ACL filtering. | PRD Section 2 explicitly excludes auth/multi-tenancy/permissions. Internal experimentation tool on public repos. | Everyone: no login flows to build. |
| **FastAPI serves everything** | Single `codesearch serve` process serves `/api/*` endpoints and React static files. No nginx, no reverse proxy. | Simplest deployment model for MVP. One command starts everything. | Lambert: implements. Ash: builds to static files served by FastAPI. |
| **Synchronous eval runs** | `POST /api/eval/run` blocks until complete. | 100–200 queries take seconds to minutes. Background workers are post-MVP complexity. | Kane: eval runs are blocking. |
| **Numbered SQL migrations (no Alembic)** | 7 tables, numbered `.sql` files with a minimal runner. | Alembic adds overhead for a small, stable schema. | Lambert: implements migration runner. |
| **CLI calls pipeline directly, not via API** | `codesearch sync`, `index`, `eval`, `query` invoke Python functions in-process. | API exists only to serve the query interface. CLI shouldn't depend on a running server. | Lambert: CLI and API share pipeline modules but are separate entry points. |
| **query_history table** | New table storing every API query with results as JSONB. | Enables result caching, query replay, and the UI's history feature. | Lambert: implements. Ash: consumes via `/api/query-history`. |

---

## UX Decisions

| Decision | What | Why | Impacts |
|----------|------|-----|---------|
| **React SPA + Vite + Shiki + Tailwind** | Minimal frontend stack. No routing library, no state management, no form library. | Syntax highlighting (Shiki, VS Code's engine) is the core display requirement. ~3 views don't justify a framework. Total deps: React, ReactDOM, Vite, Shiki, Tailwind. | Ash: builds. Lambert: serves static files. |
| **"Show the machine" design principle** | Expose scores, retriever sources, latency breakdowns, strategy labels on every result. | Unlike consumer search, the team needs to see what the system is doing to evaluate retrieval quality. | Ash: displays all metadata. Kane: provides metadata in response. |
| **3-level relevance feedback** | 👎 (0/irrelevant), 👍 (2/relevant), ⭐ (3/highly relevant). One click, no confirmation. | Minimizes friction in the judgment loop. Score 1 (marginal) omitted from UI for speed. | Ash: implements. Kane: feedback feeds eval dataset. |
| **Side-by-side comparison view** | Toggle "Compare mode" to run the same query with two different strategy configurations. | A/B comparison is the core experiment workflow from PRD Section 10. | Ash: builds two-column layout. Lambert: API supports strategy overrides. |
| **Expand-in-context feature** | Click to show N surrounding lines from the original file, with the chunk highlighted. | Helps judge chunk boundary quality and contextual relevance. | Ash: builds. Lambert: needs new `GET /api/chunk/{chunk_id}/context` endpoint. |

---

## Cross-Team Dependencies & Interfaces

### Critical Chain
```
Brett (Bicep) → Parker (Pipeline) → Kane (Retrieval) → Lambert (API) → Ash (UI)
```

### Interface Contracts

| Producer | Consumer | Interface | Notes |
|----------|----------|-----------|-------|
| Brett | Everyone | Bicep deployment outputs + Key Vault secrets | Step 0 unblocks all. Endpoints, keys, connection strings. |
| Ripley | Parker, Kane, Lambert | Protocol interfaces + data type specs | `docs/plan/architecture.md` defines all contracts. |
| Parker | Kane | Chunks + embeddings indexed in AI Search | Kane can't search until Parker populates the index. |
| Parker | Lambert | `run_pipeline()` and `RepoSyncer` as callable Python modules | CLI invokes these directly. |
| Kane | Lambert | `Retriever.retrieve()` + `Ranker.rank()` function signatures | API wraps Kane's pipeline. Strategy IDs needed for API validation. |
| Kane | Ash | `SearchResult` response schema with scores + metadata | UI renders what the API returns. |
| Lambert | Ash | OpenAPI spec at `/docs`, static file serving | Ash builds against Lambert's API contract. |
| Ash | Lambert | New endpoint: `GET /api/chunk/{chunk_id}/context` | Expand-in-context feature needs surrounding file lines. Phase 3, Week 6. |

### Shared Data Stores

| Store | Owner | Readers | Purpose |
|-------|-------|---------|---------|
| Azure AI Search | Brett (provision), Parker (write), Kane (read) | Lambert (via Kane) | Search index: chunks, embeddings, metadata |
| PostgreSQL | Brett (provision), Lambert (schema) | Parker, Kane | Metadata: repos, caches, eval results, query history |
| Blob Storage | Brett (provision) | Parker, Kane | Git clones (`repo-clones`), eval datasets (`eval-datasets`) |
| Key Vault | Brett (provision + populate) | Everyone | Secrets: connection strings, API keys |

---

## Step 0: Infrastructure Foundation (First Concrete Action)

**Owner:** Brett
**Status:** Bicep template delivered (`infra/main.bicep`, `infra/main.bicepparam`)

Step 0 is the very first milestone — before any application code. One `az deployment group create` command provisions:

| Resource | SKU | Cost |
|----------|-----|------|
| Azure AI Search | Basic | ~$75/month |
| PostgreSQL Flexible Server | B1ms | ~$13/month |
| Blob Storage | Standard LRS | ~$0.20/month |
| Key Vault | Standard | negligible |
| Log Analytics + App Insights | Free tier (5 GB) | $0 |

**Deploy:**
```bash
az group create --name rg-codesearch-dev --location eastus2
az deployment group create -g rg-codesearch-dev -f infra/main.bicep -p infra/main.bicepparam
```

**Why first:** Azure resource provisioning uncovers subscription/quota issues immediately. Parker and Kane can point at real Azure services by Week 1. Brett incrementally adds services as the team builds features.

**Unblocks:** Kane (AI Search endpoint), Parker (AI Search + OpenAI for indexing), Lambert (PostgreSQL for schema), Dallas (Blob for datasets), everyone (App Insights for telemetry).

---

## Open Questions & Pending Decisions

| Question | Owner | Context | Target |
|----------|-------|---------|--------|
| **Azure semantic ranking: Standard tier?** | Brett + Dallas | `azure_semantic` reranker requires AI Search Standard tier (~$250/month vs $75 Basic). Do we test it? | Week 3 decision |
| **Token counting strategy across models** | Parker | Different embedding models have different tokenizers. Need a consistent approach for chunk size limits. | Week 1 |
| **tree-sitter grammar coverage** | Parker | Validate coverage for all target languages (Python, TypeScript, JavaScript, Rust, Go, C#). Identify gaps. | Week 1 |
| **Eval dataset bootstrap methodology** | Kane | How to create 100+ quality query-result pairs before the system is running. Manual curation? Synthetic generation? | Week 1 |
| **Summary embedding: concatenation vs. separate fields?** | Kane | Test whether `content + summary` as one embedding outperforms two separate vector fields. | Week 3–4 |
| **GPU quota for self-hosted models** | Dallas | File NC-series quota request now despite being post-MVP. Lead time is 2–4 weeks. | Week 0 (immediate) |
| **Voyage 3.5 availability on AI Foundry** | Brett + Dallas | Verify model availability in target region. Request access if needed. | Week 0–1 |

---

## What's Next

The [roadmap](roadmap.md) defines four phases after Step 0:

| Phase | Weeks | Focus | Key Milestone |
|-------|-------|-------|---------------|
| **Phase 1** | 1–2 | Retrieval quality proof | One repo indexed, first MRR score, eval dataset exists |
| **Phase 2** | 3–5 | Pipeline & search buildout | Hybrid search working, model comparisons complete, reranking tested |
| **Phase 3** | 6–8 | Integration & experimentation | API + query UI operational, 3+ experiments with documented results |
| **Phase 4** | 9–10 | Hardening & MVP delivery | 5–10 repos indexed, eval targets hit (MRR ≥ 0.7), demo-ready |

**The single most important constraint:** the eval dataset (100+ queries, Kane, Week 1) must exist before any model comparison begins. Without ground truth, all optimization is guesswork.

For full task breakdowns, dependencies, and exit criteria per phase, see [docs/plan/roadmap.md](roadmap.md).

---

## Dual-Mode Architecture Decisions (2026-05-13)

On 2026-05-13, Drew requested a fundamental shift: the system must work **completely locally** with zero Azure dependency, using the same web application and codebase for both local and cloud-deployed modes. This triggered three new ADRs, significant changes to the roadmap, and new UX work across the team. All changes are reflected in the updated [architecture.md](architecture.md), [roadmap.md](roadmap.md), and [ux-design.md](ux-design.md).

### New Architecture Decision Records

| # | Decision | What | Why | Impacts |
|---|----------|------|-----|---------|
| ADR-005 | **Dual Storage Backend (Azure AI Search + SQLite)** | Two index backends behind the same `IndexWriterStrategy` and `RetrieverBackend` protocol interfaces. Azure AI Search for cloud experiments; SQLite + FTS5 + sqlite-vec for fully local experiments. Backend selected via `config.index.backend: "sqlite" \| "azure_search"`. | Developers shouldn't need an Azure subscription to experiment. Clone → install → serve → experiment. | Parker: implement `SQLiteWriter`, `SQLiteRetriever`. Kane: eval across both backends. Brett: no Azure changes needed. |
| ADR-006 | **Unified Local/Azure Application Architecture** | One React + FastAPI application runs in both local and Azure modes. `codesearch serve` starts the same server everywhere. No code duplication between modes. Same Docker image, different config. | Drew explicitly rejected separate local vs. cloud apps: "This is NOT two separate apps." One codebase, bug fixes apply to both modes automatically. | Ash: backend-aware feature toggling via `/api/backends`. Lambert: new discovery + pipeline routes. Brett: same Bicep, app just also runs locally. |
| ADR-007 | **Interactive Pipeline Visualization** | Web UI shows pipeline stages (sync → chunk → summarize → embed → write) as visual nodes with clickable strategy pickers. Live progress via SSE. "Run Pipeline" button triggers execution. | Lower the barrier to experimentation — not everyone wants to edit YAML. Visual config + live progress makes the experiment loop faster. | Ash: `PipelineViz.tsx`, `PipelineStage.tsx`, `StrategyPicker.tsx`, `ProgressBar.tsx`. Lambert: SSE progress endpoint. Ripley: callback hook in pipeline orchestrator. |

### SQLite Search Backend Decisions

The SQLite backend provides a fully local search experience without any external dependencies:

| Decision | What | Why |
|----------|------|-----|
| **FTS5 for BM25** | SQLite FTS5 virtual table with Porter stemming on `content`, `summary`, and `file_path` fields | Built into SQLite, supports column-weighted `bm25()` scoring matching Azure's scoring profile weights. |
| **sqlite-vec for vector search** | Loadable SQLite extension providing ANN search on embedding columns via virtual tables | Cosine distance support, virtual table interface. Separate virtual tables for `content_vector` and `summary_vector`. |
| **Manual RRF in Python** | BM25 scores from FTS5 and vector scores from sqlite-vec fused via RRF in Python code | No way to do hybrid fusion inside SQLite. The Python implementation uses the same `rrf_k` parameter as Azure, keeping results comparable. Bonus: k is tunable (Azure's k=60 is fixed). |
| **Post-filtering for vector queries** | sqlite-vec doesn't support pre-filter on kNN. Over-fetch (k×3) and filter in Python. | Adequate at MVP scale (<100K chunks). Simpler than custom index integration. |
| **Single SQLite file** | One `.db` file at `./data/index.db` replaces both Azure AI Search (search index) and PostgreSQL (metadata/caches) in local mode | Zero-config, portable — share an experiment by copying a file. Gitignored. |
| **SQLite-compatible metadata schema** | All 7 PostgreSQL metadata tables ported to SQLite-compatible DDL. `MetadataStore` protocol abstracts the difference. | Pipeline code uses protocol methods, never touches DB directly. Same code, different backends. |

**Known limitations vs. Azure AI Search:**
- No Azure semantic ranker — Ranker strategy falls back to `cross_encoder` or `passthrough`.
- sqlite-vec kNN is exact (flat index) — slower than HNSW at large scale. Acceptable for MVP corpus.
- Single-writer limitation — not suitable for multi-user deployment.
- FTS5 tokenization is simpler than Lucene analyzers — BM25 results may differ slightly between backends.

### Pipeline Event System for Real-Time Progress

| Decision | What | Why |
|----------|------|-----|
| **EventSink protocol** | Pipeline orchestrator accepts an `EventSink` parameter and emits structured events (`StageStarted`, `StageProgress`, `FileProcessed`, `EmbeddingComputed`, etc.). CLI and UI modes provide different implementations. | Keeps pipeline code mode-agnostic. No `if cli_mode` branching. Testing uses `NullEventSink`. |
| **SSE over WebSocket** | Pipeline progress uses Server-Sent Events via `GET /api/pipeline/events`, not WebSocket. | Progress is unidirectional (server → client). SSE is simpler, auto-reconnects, works over standard HTTP. FastAPI supports it natively via `StreamingResponse`. |
| **Single-threaded pipeline runs** | `POST /api/pipeline/run` executes in a background thread. Concurrent run requests return `409 Conflict`. | MVP simplicity. No job queue, no worker processes. |
| **Strategy discovery endpoint** | `GET /api/config/strategies` returns all registered strategies with JSON Schema config descriptors. | UI renders strategy dropdowns and dynamic config forms automatically. New strategies appear in UI as soon as they're registered in code. |

### Local-First Development Workflow

The minimal local experiment loop now requires **only Python and git** — no Azure account, no API keys (if using a local embedding model):

```
$ git clone <this repo>
$ pip install -e .
$ codesearch serve
→ Opens browser to http://localhost:8000
→ Add a repo URL, select strategies, click "Run Pipeline"
→ Watch progress in real-time, search immediately when done
```

| Decision | What | Why |
|----------|------|-----|
| **`codesearch serve` as unified entrypoint** | One command starts FastAPI + React UI with SQLite backend by default. No separate local vs. Azure startup. | Zero-config for newcomers. Same command in both modes. |
| **`configs/local-default.yaml` shipped** | Pre-configured for `backend: sqlite` with sensible local defaults. No Azure credentials required. | Out-of-box local experience without editing config. |
| **Local embedding options** | OpenAI-compatible local models (ollama, HuggingFace TEI), cloud API with key, or BM25-only retrieval (skip embeddings entirely). | Flexibility for different local setups. BM25-only is the true zero-dependency path. |
| **Backend discovery endpoint** | `/api/backends` returns which backends are available and active. UI adapts (hides Azure-only options in local mode). | Graceful degradation — no broken UI elements when Azure isn't configured. |
| **Per-request backend override** | `POST /api/query` accepts `strategy.backend` to override the configured default. | A/B comparison in the UI — run the same query against SQLite and Azure AI Search side by side. |

### Updated Roadmap: Local-First Phasing

The critical path changed significantly. Phase 1 no longer depends on Azure infrastructure:

| Change | Before (2026-05-12) | After (2026-05-13) |
|--------|---------------------|---------------------|
| **Phase 1 backend** | Azure AI Search (required Brett's Bicep first) | SQLite (no Azure dependency) |
| **Phase 1 critical path** | Brett → Parker → Kane | Parker (SQLite) → Kane (local eval) |
| **Azure AI Search timing** | Phase 1 (Week 1) | Phase 2 (Week 3) |
| **Brett's Bicep** | Blocking — had to be Step 0 | Parallel — continues but no longer gates Phase 1 |
| **Pipeline visualization** | Not in original scope | Phase 2 (basic controls, Week 3–4), Phase 3 (full DAG, Week 7) |
| **Pipeline UI slot** | N/A | New Phase 3.5 (Weeks 7–9) for Ash's pipeline visualization work |

**New exit criterion:** Both SQLite and Azure AI Search must produce comparable eval scores. Acceptable delta TBD (suggested ≤5% MRR difference). Kane adds backend comparison to eval harness.

**Updated critical chain:**
```
Phase 1: Parker (SQLite) → Kane (local eval)           [no Azure dependency]
Phase 2: Brett (Azure) → Parker (AI Search writer) → Kane (backend parity eval)
```

### UX Changes

| Decision | What | Why | Owner |
|----------|------|-----|-------|
| **4-tab navigation** | Replace ad-hoc header links with persistent tabs: Search, Pipeline, Experiments, Admin. Add React Router (hash-based). | 4+ views warrant structured navigation. Previously avoided for 3 views. | Ash |
| **Pipeline visualization page** | 5-stage flow as visual diagram with clickable stage cards expanding into config forms. Strategy dropdowns with strategy-specific fields. | Visual config is faster than YAML editing, especially for non-CLI team members. | Ash |
| **Global mode toggle** | Single toggle in app header switches between Local (SQLite) and Azure AI Search. Affects both search and pipeline index writing. | Mode is system-wide — keeping it global simplifies the mental model. Strategy dropdowns dynamically disable unavailable options per mode. | Ash |
| **Pipeline progress UI** | Progress bar with stage-level detail (files processed, chunks created, embeddings computed, cache hits). Polling at 2–3s intervals for MVP, SSE post-MVP. | Real-time visibility into pipeline execution. Polling is simpler than WebSocket for the update interval we need. | Ash + Lambert |
| **Run history in pipeline view** | Previous pipeline runs listed with configs and metrics for comparison. | Supports the experiment-compare-iterate workflow from the pipeline page itself. | Ash |

### New Cross-Team Dependencies

| Producer | Consumer | Interface | Timeline |
|----------|----------|-----------|----------|
| Lambert | Ash | `POST /api/pipeline/run` (pipeline execution) | Week 3 |
| Lambert | Ash | `GET /api/pipeline/events` (SSE progress) | Week 3 |
| Lambert | Ash | `GET /api/config/strategies` (strategy discovery) | Week 3 |
| Lambert | Ash | `GET /api/backends` (backend discovery) | Week 3 |
| Parker | Lambert | `EventSink` protocol + progress callback hook | Week 3 |
| Parker/Lambert | Kane | `MetadataStore` protocol (SQLite + PostgreSQL) | Week 3 |
| Kane | Ripley | SQLite vs. Azure AI Search quality delta (eval results) | Week 4 |

### New Open Questions (from Dual-Mode Changes)

| Question | Owner | Target |
|----------|-------|--------|
| SQLite vs. Azure AI Search quality threshold (suggested ≤5% MRR delta) | Kane (data), Ripley (decision) | End of Week 4 |
| sqlite-vec fixed-dimension handling when switching embedding models | Parker | Week 2 |
| Default local embedding model for zero-API-key experiments | Kane | Week 2 |
| Frontend build integration into Python package (`pip install` distribution) | Ash | Week 3 |
| Pipeline visualization scope for MVP (read-only vs. run-capable) | Ash (proposal), Ripley (decision) | End of Week 3 |
| Should Experiments tab show pipeline runs, eval runs, or both? | Ash | Week 3 |
