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

## Open Cross-Team Dependencies

| Need | From | For | By |
|------|------|-----|----|
| AI Search Basic tier confirmation | Brett, Dallas | Kane | Week 0 |
| Chunk context API endpoint | Lambert | Ash | Week 6 |
| `Retriever.retrieve()` / `Ranker.rank()` signatures | Kane | Lambert | Week 2 |
| `run_pipeline()` / `RepoSyncer` as callable modules | Parker | Lambert | Week 2 |
| Index schema finalized | Kane | Parker | Week 2 |
| PostgreSQL + AI Search + OpenAI provisioned | Brett | Parker, Kane | Week 2 |
| At least one repo indexed | Parker | Kane (eval dataset) | Week 1 |

## Governance

- All meaningful changes require team consensus
- Document architectural decisions here
- Keep history focused on work, decisions focused on direction
