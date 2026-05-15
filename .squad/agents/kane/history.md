# Kane — History

## Project Context

**Project:** code-search — A code search system with embedding pipelines, vector search, hybrid retrieval, and Azure infrastructure.
**User:** Drew Robbins
**Role:** Search / Retrieval Engineer — hybrid search, RRF fusion, reranking, search quality (MRR/NDCG)

## Learnings

### 2026-05-12 — Search & Retrieval Design

**Key decisions:**
- Azure AI Search native hybrid queries handle BM25 + vector + RRF in a single round-trip; no client-side merge needed for the primary `hybrid_rrf` strategy. RRF k=60 is hardcoded by Azure — only tunable when we do client-side fusion (multi-model).
- Three BM25 searchable fields: `content` (standard analyzer), `summary` (English analyzer with stemming), `file_path` (custom path hierarchy analyzer). Scoring profile boosts file_path 2x and summary 1.5x.
- Reranking order: passthrough → cross_encoder → azure_semantic → llm_rerank. Cross-encoder (`ms-marco-MiniLM-L-6-v2`) is the default; it's web-trained, not code-trained, but out-of-domain cross-encoders still help 5–15% NDCG.
- MRR relevance threshold set at ≥2 (not ≥1) — marginal results don't count as "found."
- Shadow indexing uses separate Azure AI Search indexes per experiment. Rule: if index content changes, use shadow index; if only query-time behavior changes, reuse the same index.
- Strategy comparison plan: baselines first (BM25 vs vector), then hybrid proof, then embedding model selection, then reranking, then chunking. Embedding choice before reranking because recall@100 is the ceiling reranking can't fix.

**Key file paths:**
- Search & retrieval design: `docs/plan/search-retrieval.md`
- PRD: `docs/prd-code-search-mvp.md`
- Architecture: `docs/plan/architecture.md`
- Roadmap: `docs/plan/roadmap.md`
- Eval dataset (future): `eval/dataset.json`

**Dependencies:**
- Need Parker: first indexed repo by end of Week 1, embedding model choice by Week 2, summary embeddings by Week 3.
- Need Brett: Azure AI Search instance (Basic tier recommended over Free for 15 indexes), PostgreSQL for eval tables.
- Need Lambert: eval_judgments table migration by Week 1, /search API by Week 6.

### 2026-05-13 — SQLite Search Backend Design

**Key decisions:**
- Added SQLite as an alternative search backend to Azure AI Search. Uses sqlite-vec for vector kNN and FTS5 for BM25 full-text search. Manual RRF fusion in Python replaces Azure's built-in hybrid.
- Backend abstraction via `RetrieverStrategy` protocol — `AzureAISearchRetriever` and `SQLiteRetriever` both return `list[ScoredChunk]` with identical structure. Consumers (eval harness, API, CLI) are backend-agnostic.
- Same abstraction for IndexWriter: `AzureAISearchIndexWriter` and `SQLiteIndexWriter` behind `IndexWriterStrategy` protocol.
- Manual RRF is actually better for experiments than Azure's black box: tunable k, visible per-list ranks, weighted RRF variant possible, custom fusion strategies trivial to swap.
- FTS5 column weights (content=1.0, summary=1.5, file_path=2.0) match Azure scoring profile exactly via `bm25()` function parameters.
- SQLite metadata tables mirror PostgreSQL schema for fully local operation (repos, indexing_runs, chunk_cache, summary_cache, eval_runs, eval_judgments).
- sqlite-vec filter limitation: no pre-filter on kNN queries. Workaround: over-fetch (k*3) and post-filter. Adequate for MVP corpus size (<1M chunks).
- `azure_semantic` ranker is the only backend-specific component — not available with SQLite. Config validator rejects this combination.
- Backend is now a tracked variable in eval runs. Cross-backend comparison tells us if Azure's HNSW or fixed k=60 materially affects quality.

**Key tradeoffs documented:**
- SQLite: zero setup, free, <10ms latency, unlimited shadow indexes, full RRF control. Limited to single-writer, no semantic ranker, ~500K chunk practical limit.
- Azure AI Search: managed HNSW, concurrent access, semantic ranker, production SLA. Costs $75/mo, 50-200ms latency, fixed k=60.

**Files modified:**
- `docs/plan/search-retrieval.md` — Added Sections 8-12 covering SQLite backend, abstraction layer, index schema, RRF implementation, eval consistency, and tradeoffs.

### 2026-05-15 — Eval Bootstrapping, Latency Observability, Testable Hypotheses

- Updated `docs/plan/search-retrieval.md` with four targeted improvements:
  1. **Eval dataset bootstrapping methodology (Section 3.6):** Flask/Requests/Click repos, ~80 queries (40 manual + 40 LLM-assisted), 2-grader protocol, 0–3 relevance scale. 50 queries by Week 1 (hard gate), 100+ by Week 2.
  2. **Query latency observability (Section 3.8):** Mandatory `embed_ms`, `retrieve_ms`, `rerank_ms`, `total_ms` on every query result. Baseline p50/p95/p99 per strategy combo.
  3. **BM25 weights as hypotheses (Section 1.4):** `file_path: 2.0x`, `summary: 1.5x` marked as initial hypotheses for Phase 2 eval sweep across `{1.0, 1.5, 2.0, 3.0}`.
  4. **Summary quality validation (Section 5.5):** Indirect NDCG comparison (`hybrid_rrf` vs `hybrid_rrf_summary`) + Phase 2 stretch 50-sample human rating.
- Decision record merged to `.squad/decisions.md` by Scribe.
