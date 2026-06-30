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

### 2026-05-15 — Per-Repo Eval Breakdowns & Repo Diversity Experiments

**Changes made:**

1. **`src/codesearch/eval/harness.py` — per-repo metric slicing:**
   - Added `target_repos: list[str]` to `QueryEvalResult` so repo info flows through to metric aggregation.
   - Added `metrics_by_repo: dict[str, dict[str, float]]` and `metrics_by_repo_category: dict[str, dict[str, float]]` to `EvalResult`. The repo×category key format is `"repo_id:category"`.
   - `run_eval()` now computes per-repo metrics and per-repo×category matrix alongside existing per-category breakdowns. Groups queries by `target_repos` field from the eval dataset.
   - `print_report()` prints "Per repo:" and "Per repo × category:" sections.
   - `compare()` prints per-repo MRR/NDCG@10 deltas between two runs.
   - `result_to_json()` includes `metrics_by_repo` and `metrics_by_repo_category` in serialized output.

2. **`docs/plan/experiments.md` — repo diversity experiments:**
   - Added EXP-011 through EXP-015 covering repo size impact, programming language impact, spoken language impact, cross-repo eval stability, and OOP vs functional vs scripting code.
   - Added "Planned Eval Repo Expansion" table documenting Phase 1–3 repo diversity axes.

**Key design decisions:**
- `metrics_by_repo_category` uses string keys (`"repo_id:category"`) instead of tuple keys for JSON serializability. Tuples would break `result_to_json()`.
- A query can target multiple repos (e.g., cross-repo queries). Per-repo metrics include a query in every repo it targets. This means per-repo query counts may sum to more than the total query count.
- Cross-repo eval stability (EXP-014) uses per-repo metrics diff to detect regression — flag any >1% MRR delta as regression when adding new repos.

### 2026-05-15 — Phase 1 Implementation: Eval Dataset + Search Module + Eval Harness

**What was built:**

1. **Eval dataset (`eval/dataset.json`):** 55 queries across FastAPI (24), Click (10), Rich (21). Distribution: 25 conceptual (45%), 18 navigational (33%), 12 dependency (22%). All expected_results marked `verified: false` — need validation after first indexing run.

2. **Shared models (`src/codesearch/models.py`):** `Chunk` and `Summary` dataclasses — the contract between ingestion and retrieval. Parker imports from here.

3. **Index schema (`src/codesearch/index/schema.py`):** `FieldDef` dataclass defining every index field with metadata (filterable, searchable, boost_weight). `generate_sqlite_ddl()` produces full SQLite DDL including FTS5 virtual table, sqlite-vec virtual tables, sync triggers, and indexes.

4. **Search module (`src/codesearch/search/`):**
   - `base.py`: `RetrieverStrategy` and `RankerStrategy` protocols, `ScoredChunk` dataclass.
   - `sqlite_retriever.py`: Working `SQLiteRetriever` with real FTS5 BM25 queries (column weights 1.0/1.5/2.0), sqlite-vec cosine kNN, and manual RRF fusion. `reciprocal_rank_fusion()` as a standalone function. Post-filtering workaround for sqlite-vec's no-pre-filter limitation (over-fetch 3x).
   - `ranker.py`: `PassthroughRanker` (no-op) and `CrossEncoderRanker` (lazy-loads sentence-transformers, default model `ms-marco-MiniLM-L-6-v2`).
   - `__init__.py`: `RETRIEVER_REGISTRY` with 4 SQLite strategy IDs.

5. **Eval module (`src/codesearch/eval/`):**
   - `metrics.py`: `mrr()`, `ndcg()`, `recall_at_k()`, `precision_at_k()` — mathematically correct, threshold-configurable.
   - `harness.py`: `EvalHarness` class with `load_dataset()`, `run_eval()`, `compare()`, `print_report()`, `result_to_json()`. Per-category metric breakdowns. Latency percentile tracking.

**Key implementation decisions:**
- FTS5 `bm25()` returns negative scores (lower = better); we negate to positive (higher = better) for consistent scoring direction.
- sqlite-vec returns cosine distance; we convert to similarity (1 - distance).
- `_serialize_f32()` packs float vectors to little-endian bytes for sqlite-vec.
- Eval harness maps results to relevance via `file_path` match (not chunk_id, since IDs don't exist pre-indexing).
- Harness stores config snapshot with every run for reproducibility.

**What's blocked:**
- No indexed data to test against yet. Waiting on Parker's IndexWriter + first repo ingest.
- CrossEncoderRanker is a real implementation but untested (needs `sentence-transformers` installed).
- Eval expected_results need post-indexing validation pass.

**Files created:**
- `src/codesearch/__init__.py`
- `src/codesearch/models.py`
- `src/codesearch/index/__init__.py`
- `src/codesearch/index/schema.py`
- `src/codesearch/search/__init__.py`
- `src/codesearch/search/base.py`
- `src/codesearch/search/sqlite_retriever.py`
- `src/codesearch/search/ranker.py`
- `src/codesearch/eval/__init__.py`
- `src/codesearch/eval/metrics.py`
- `src/codesearch/eval/harness.py`
- `eval/dataset.json`
- `.squad/decisions/inbox/kane-phase1-eval-retrieval.md`

### 2026-05-25 — NDCG Normalization Bug Fix

**Problem:** NDCG values exceeded 1.0 because the eval dataset has coarse-grained (file-level) ground truth. Multiple retrieved chunks from the same file all receive the same relevance score, so the actual DCG could exceed the ideal DCG (which was computed from only 2-3 expected results per query).

**Fix:** In `ndcg()` in `src/codesearch/eval/metrics.py`, the ideal DCG is now computed from the union of the pre-defined ideal relevances AND positive relevances found in actual results. This way, if retrieval surfaces more relevant chunks than the ground truth anticipated, the ideal accounts for them, keeping NDCG in [0, 1].

**Verification:** Test case with 5 relevant chunks but only 2 in ideal list now produces NDCG@10 = 0.816 (was >1.0 before).

**Key insight:** When ground truth is at a coarser granularity (file) than retrieval (chunk), the ideal set must be dynamically expanded to include discovered relevances. This is standard practice in IR when relevance judgments are incomplete (unjudged-as-relevant pooling).

### 2026-06-30 — EXP-7: Code-Aware Cross-Encoder (REJECTED)

**Result:** mxbai-rerank-base-v2 produced MRR 0.1506 (+4% vs EXP-6) but catastrophic Recall@10 regression (0.4606, -34.8%). NDCG@10 also dropped 14.4%.
**Root cause:** The model's scoring distribution is very different from ms-marco — it aggressively rescores code chunks and pushes many relevant results below the top-10 cutoff. Being "code-aware" doesn't help if the model wasn't trained on code relevance judgments.
**Decision:** Keep ms-marco-MiniLM-L-6-v2. Focus shifts to improving fusion (weighted RRF) or embedding quality rather than reranker swaps.
**Key insight:** For code search, a smaller model trained on web passages (ms-marco) still outperforms larger general rerankers because it at least preserves the ordering from hybrid retrieval. The reranker should help precision without destroying recall.
