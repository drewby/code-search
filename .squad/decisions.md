# Squad Decisions

## Active Decisions

### ADR-001: Python 3.12+ as Primary Language
- **Date:** 2026-05-12 | **Author:** Ripley | **Status:** Proposed
- All pipeline, CLI, eval, and API code in Python. React for frontend. FastAPI for API. Tree-sitter bindings, embedding SDKs, and eval metrics libraries are Python-first.
- **Ref:** `docs/plan/architecture.md`

### ADR-002: Azure AI Search as Vector Store
- **Date:** 2026-05-12 | **Author:** Ripley | **Status:** Proposed
- Azure AI Search for all search operations. pgvector only for embedding cache in PostgreSQL. Native hybrid search with built-in RRF is the deciding factor.
- **Ref:** `docs/plan/architecture.md`

### ADR-003: Strategy Pattern via Protocol + Registry
- **Date:** 2026-05-12 | **Author:** Ripley | **Status:** Proposed
- Every swappable pipeline stage (Chunker, Summarizer, Embedder, Retriever, Ranker) uses a Python Protocol interface with a dict-based registry. YAML config names a `strategy_id`, factory resolves it. No DI framework.
- **Ref:** `docs/plan/architecture.md`

### ADR-004: Incremental Indexing via Content Hashing
- **Date:** 2026-05-12 | **Author:** Ripley | **Status:** Proposed
- Three-layer dedup: git-diff at file level, content-hash at chunk level for embedding reuse, content-hash + prompt-version at summary level. Caches in PostgreSQL. Zero API calls for unchanged code.
- **Ref:** `docs/plan/architecture.md`

### Infrastructure Step 0 — Foundation Bicep
- **Date:** 2026-05-12 | **Author:** Brett | **Status:** Proposed
- Created `infra/main.bicep` and `infra/main.bicepparam`. AI Search Basic tier ($75/mo, 15 indexes/2GB). PostgreSQL Flexible B1ms. Key Vault with RBAC. All secrets auto-stored in Key Vault. Estimated MVP cost ~$70–90/month.
- **Ref:** `infra/main.bicep`, `docs/plan/infrastructure.md`

### MVP Roadmap & Sprint Plan
- **Date:** 2026-05-12 | **Author:** Dallas | **Status:** Proposed
- 10-week phased roadmap: Step 0 (Week 0) infra, Phase 1 (Weeks 1–2) retrieval quality proof, Phase 2 (Weeks 3–5) hybrid pipeline/RRF/reranking, Phase 3 (Weeks 6–8) API/UI, Phase 4 (Weeks 9–10) scale + MVP delivery. Eval dataset (100+ queries) is a hard gate before model comparison.
- **Ref:** `docs/plan/roadmap.md`

### Search & Retrieval Design
- **Date:** 2026-05-12 | **Author:** Kane | **Status:** Proposed
- AI Search Basic tier needed for shadow indexing A/B experiments. BM25 scoring profile with field weights (`file_path` 2.0x, `summary` 1.5x). Eval dataset of 100+ queries owned by Kane (Week 1). Semantic ranking requires Standard tier (optional).
- **Ref:** `docs/plan/search-retrieval.md`

### Ingestion Pipeline Design
- **Date:** 2026-05-12 | **Author:** Parker | **Status:** Proposed
- Renames handled as delete + add. Embedding cache uses BYTEA (not pgvector). Content-hash (SHA-256) is universal cache key. Index Writer deletes all old chunks on file modification. Summary cache key includes `prompt_version`.
- **Ref:** `docs/plan/ingestion-pipeline.md`

### API & Backend Design
- **Date:** 2026-05-12 | **Author:** Lambert | **Status:** Proposed
- No auth for MVP. FastAPI serves API + static frontend. Synchronous eval runs. Numbered SQL migrations (no Alembic). CLI calls pipeline directly (not via API). Added `query_history` table for caching/replay.
- **Ref:** `docs/plan/api-backend.md`

### UX Tech Stack and Design Approach
- **Date:** 2026-05-12 | **Author:** Ash | **Status:** Proposed
- React SPA with Vite, Shiki (syntax highlighting), Tailwind CSS. Served as static files from FastAPI's `/static` mount. No separate frontend server. Needs Lambert to add `GET /api/chunk/{chunk_id}/context` endpoint by Phase 3.
- **Ref:** `docs/plan/ux-design.md`

### Dual-Mode Architecture (2026-05-13)

#### ADR-005: Dual Storage Backend (Azure AI Search + SQLite)
- **Date:** 2026-05-13 | **Author:** Ripley | **Status:** Accepted
- Two index backends behind `IndexWriterStrategy` and `RetrieverBackend` protocols. Azure AI Search for cloud; SQLite + FTS5 + sqlite-vec for fully local. Config field `index.backend: "sqlite" | "azure_search"`. Developers can clone → install → serve → experiment with zero Azure dependency.
- **Ref:** `docs/plan/architecture.md`

#### ADR-006: Unified Local/Azure Application Architecture
- **Date:** 2026-05-13 | **Author:** Ripley | **Status:** Accepted
- One React + FastAPI app runs in both local and Azure modes. Backend selection is configuration-only. No code duplication, one Docker image. Ash builds backend-aware feature toggling via `/api/backends` discovery endpoint.
- **Ref:** `docs/plan/architecture.md`

#### ADR-007: Interactive Pipeline Visualization
- **Date:** 2026-05-13 | **Author:** Ripley | **Status:** Accepted
- Web UI shows pipeline stages (sync → chunk → summarize → embed → write) as visual nodes with strategy pickers. Live progress via SSE. Click "Run" to execute. Lowers experimentation barrier vs. editing YAML.
- **Ref:** `docs/plan/architecture.md`

#### SQLite as Alternative Search Backend
- **Date:** 2026-05-13 | **Author:** Kane | **Status:** Proposed
- SQLite FTS5 for BM25 (Porter stemming), sqlite-vec for kNN vector search, manual Python RRF with tunable k. Post-filtering for vector queries (over-fetch k*3). Sub-10ms local latency vs. 50-200ms Azure. Unlimited shadow indexes (copy .db file). Single-writer limitation acknowledged — not for multi-user production.
- **Ref:** `docs/plan/search-retrieval.md`

#### Dual IndexWriter & EventSink Protocol
- **Date:** 2026-05-13 | **Author:** Parker | **Status:** Proposed
- `IndexWriterStrategy` protocol with `AzureSearchIndexWriter` and `SQLiteIndexWriter` in registry. `EventSink` protocol for pipeline progress (StageStarted, StageProgress, FileProcessed, etc.) — mode-agnostic, fire-and-forget. `MetadataStore` protocol with PostgreSQL and SQLite implementations. Each strategy exposes `config_schema()` returning JSON Schema for UI rendering.
- **Ref:** `docs/plan/ingestion-pipeline.md`

#### Dual Storage Backend API
- **Date:** 2026-05-13 | **Author:** Lambert | **Status:** Proposed
- `IndexBackend` protocol with `search()`, `upsert()`, `delete()`, `count()`, `health_check()`. SQLite as unified local store (single .db replaces both Azure AI Search and PostgreSQL). SSE for pipeline progress (`/api/pipeline/events`). Backend selection: config + per-request override + auto-detection. Pipeline runs single-threaded, one-at-a-time (409 Conflict on concurrent).
- **Ref:** `docs/plan/api-backend.md`

#### Pipeline Visualization & Mode Switcher UX
- **Date:** 2026-05-13 | **Author:** Ash | **Status:** Proposed
- 4-tab navigation (Search, Pipeline, Experiments, Admin). Pipeline view shows 5-stage flow as interactive config with strategy dropdowns. Polling over WebSocket for MVP progress (2-3s interval). Global local/Azure mode toggle in header. Pipeline UI in Phase 3.5 (Weeks 7-9).
- **Ref:** `docs/plan/ux-design.md`

#### Local-First Roadmap Phasing
- **Date:** 2026-05-13 | **Author:** Dallas | **Status:** Accepted
- SQLite as Phase 1 backend (removes Brett→Parker dependency). Azure AI Search deferred to Phase 2 Week 3. Pipeline viz phased: basic controls Week 3, run history Week 4, full DAG Week 7. Eval harness must compare both backends (≤5% MRR delta target). Updated critical path: Phase 1 Parker→Kane (no Azure), Phase 2 Brett→Parker→Kane (Azure parity).
- **Ref:** `docs/plan/roadmap.md`

#### Consolidated Decisions Overview
- **Date:** 2026-05-12 | **Author:** Ripley | **Status:** Delivered
- Created `docs/plan/decisions-overview.md` — single document synthesizing all technical decisions from plan docs and decision inbox. Executive summary, all ADRs, infrastructure, search, ingestion, API, UX decisions, cross-team dependencies, and open questions.
- **Ref:** `docs/plan/decisions-overview.md`

### Aspire Integration (2026-05-14)

#### ADR-008: Aspire Orchestration for Local Development
- **Date:** 2026-05-14 | **Author:** Brett | **Status:** Proposed
- TypeScript AppHost using `AddUvicornApp` (Python/FastAPI backend) and `AddViteApp` (React frontend). OTLP telemetry routed to Aspire Dashboard for unified traces, metrics, and logs. Dual local/Azure mode: local uses Aspire Dashboard, Azure uses Application Insights. Observability integration via OpenTelemetry SDK in both services.
- **Ref:** `docs/plan/infrastructure.md`

### Design Gap Analysis (2026-05-15)

#### Chunk ID Stability & Vector Field Sizing
- **Date:** 2026-05-15 | **Author:** Parker | **Status:** Proposed
- Chunk ID formula changed from `SHA256(repo_id + file_path + chunk_index)` to `SHA256(repo_id + file_path + content_hash + start_line)` — stable across re-indexing, eliminates orphaned eval judgments. Added tokenizer/embedding model mismatch validation warning. Added vector field sizing table: ~6KB/chunk (identity only, ~330K chunks on Basic) to ~36KB+/chunk (all enrichments × 2 languages, ~55K chunks on Basic).
- **Ref:** `docs/plan/ingestion-pipeline.md`

#### Multi-Enrichment Pipeline & Configurable Tokenizer
- **Date:** 2026-05-15 | **Author:** Parker | **Status:** Proposed
- Generalized summarizer to 1:N enrichment pipeline: `Chunk → List[Enrichment] → Dict[field_name, Vector]`. Enrichment types: identity, llm_summary, query_prediction, docstring_extract. Cache key now `SHA256(content_hash + type + language + version)`. `TokenizerStrategy` protocol with 4 implementations (tiktoken_cl100k, tiktoken_o200k, sentencepiece, character_estimate). `SUMMARIZER_REGISTRY` replaced by `ENRICHMENT_REGISTRY`.
- **Ref:** `docs/plan/ingestion-pipeline.md`

#### Eval Dataset Bootstrapping, Latency Observability & Testable Hypotheses
- **Date:** 2026-05-15 | **Author:** Kane | **Status:** Proposed
- Eval bootstrapping: Flask/Requests/Click repos, ~80 queries (40 manual + 40 LLM-assisted), 2-grader protocol, 0–3 relevance scale. 50 queries graded by Week 1 (hard gate). Latency observability: mandatory `embed_ms`, `retrieve_ms`, `rerank_ms`, `total_ms` fields on every query result; p50/p95/p99 per strategy combo. BM25 field weights (`file_path: 2.0x`, `summary: 1.5x`) marked as hypotheses for Phase 2 eval sweep. Summary quality validation: compare `hybrid_rrf` vs `hybrid_rrf_summary` NDCG@10; Phase 2 stretch 50-sample human rating.
- **Ref:** `docs/plan/search-retrieval.md`

#### Experiments & Hypotheses Tracking Log
- **Date:** 2026-05-15 | **Author:** Ripley | **Status:** Delivered
- Created `docs/plan/experiments.md` — living research backlog of 10 experiments covering chunking, retrieval tuning, embedding model comparison, and backend parity. Entries graduate into ADRs or roadmap items once data is collected. Kane owns EXP-004/005/010, Parker owns EXP-001/002.
- **Ref:** `docs/plan/experiments.md`

## Open Cross-Team Dependencies

| Need | From | For | By |
|------|------|-----|----|
| AI Search Basic tier confirmation | Brett, Dallas | Kane | Week 3 (Phase 2) |
| Chunk context API endpoint | Lambert | Ash | Week 6 |
| `Retriever.retrieve()` / `Ranker.rank()` signatures | Kane | Lambert | Week 2 |
| `run_pipeline()` / `RepoSyncer` as callable modules | Parker | Lambert | Week 2 |
| Index schema finalized | Kane | Parker | Week 1 |
| SQLite IndexWriter + Retriever | Parker, Kane | Lambert, Ash | Week 2 |
| `IndexBackend` / `MetadataStore` protocol interfaces | Ripley | Parker, Lambert, Kane | Week 1 |
| `/api/pipeline/run` + SSE progress | Lambert | Ash | Week 3 |
| `/api/backends` discovery endpoint | Lambert | Ash | Week 3 |
| `config_schema()` on all strategies | Parker | Lambert, Ash | Week 3 |
| Backend parity eval (≤5% MRR delta) | Kane | Ripley (decision) | Week 4 |
| At least one repo indexed (SQLite) | Parker | Kane (eval dataset) | Week 1 |

## Governance

- All meaningful changes require team consensus
- Document architectural decisions here
- Keep history focused on work, decisions focused on direction
