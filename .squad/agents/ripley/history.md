# Ripley — History

## Project Context

**Project:** code-search — A code search system with embedding pipelines, vector search, hybrid retrieval, and Azure infrastructure.
**User:** Drew Robbins
**Role:** Dev Lead / Architect — system design decisions, technical quality, PR review

## Learnings

### 2026-05-12 — Architecture Design Document Created

**Decisions made:**
- **ADR-001:** Python 3.12+ as primary language. tree-sitter bindings, embedding SDKs, and eval metric libraries make Python the only practical choice for an experiment platform.
- **ADR-002:** Azure AI Search as vector store. Native hybrid search with built-in RRF is the deciding factor over pgvector. pgvector used only for embedding cache in PostgreSQL.
- **ADR-003:** Strategy pattern via Python Protocols + plain dict registries. No DI framework, no plugin system. Swap a strategy by changing one line in YAML.
- **ADR-004:** Incremental indexing via three-layer content hashing (file-level git diff, chunk-level content hash for embeddings, content hash + prompt version for summaries).

**Key patterns:**
- All pipeline stages (Chunker, Summarizer, Embedder, Retriever, Ranker) implement Protocol interfaces with strategy registries.
- Pipeline orchestrator is synchronous, single-process CLI. No microservices for MVP.
- Config system: single YAML file with env var interpolation. Config snapshots stored in PostgreSQL for reproducibility.
- Brett's Bicep foundation (Step 0) deploys first: resource group, AI Search, PostgreSQL, Blob Storage. Application code layers on top.

**Key files:**
- Architecture doc: `docs/plan/architecture.md`
- PRD: `docs/prd-code-search-mvp.md`
- Roadmap: `docs/plan/roadmap.md`

**User preferences:**
- Drew wants simplicity and swappability. Experimentation-first, not production-first.
- Drew explicitly asked Brett to deliver a basic Bicep script as Step 0 before any application code.

**Open questions assigned:**
- Parker: token counting strategy across models, tree-sitter grammar coverage
- Kane: eval dataset bootstrap methodology, summary embedding concatenation approach

### 2026-05-13 — Dual-Mode Architecture Update (ADR-005, ADR-006, ADR-007)

**Requested by:** Drew Robbins

**Decisions made:**
- **ADR-005:** Dual Storage Backend — Azure AI Search + SQLite behind common interfaces. SQLite uses FTS5 for BM25 and sqlite-vec for vector search. RRF fusion implemented in Python for SQLite backend. Backend selected via `config.index.backend`.
- **ADR-006:** Unified Local/Azure Application Architecture — one React+FastAPI app, not two. Same code runs locally and in Azure. Configuration determines available backends. Zero code duplication.
- **ADR-007:** Interactive Pipeline Visualization — web UI shows pipeline stages as visual nodes with strategy pickers. Users configure and run pipelines interactively. Progress streams via SSE. Reuses the same pipeline orchestrator code.

**Key architectural changes:**
- `IndexWriter` and `Retriever` now have backend-agnostic protocol interfaces (`IndexWriterStrategy`, `RetrieverBackend`).
- New files: `sqlite_writer.py`, `sqlite_retriever.py`, `local_db.py`, `pipeline_routes.py`, `backend_routes.py`.
- New `frontend/` directory with React SPA (Vite, TypeScript).
- New `configs/local-default.yaml` for zero-Azure local mode.
- Updated data flow diagram to show backend selection path.
- Added guiding principle #6: "Local-first, cloud-optional."

**Key patterns:**
- Backend selection is a config concern, not a code concern. The pipeline orchestrator doesn't know which backend it's writing to.
- Pipeline visualization is a UI wrapper around existing `Pipeline.run(config)` — no separate pipeline code.
- SSE (Server-Sent Events) for live progress, not WebSockets. Simpler, sufficient.

**New open questions assigned:**
- Parker: sqlite-vec dimension handling across model switches
- Kane: recommended local embedding model for zero-API-key experiments
- Ash: frontend build integration into Python package distribution

### 2026-05-12 — Consolidated Decisions Overview Created

**Task:** Drew requested a single document synthesizing all decisions across the 7 plan docs and 7 decision inbox files.

**Output:** `docs/plan/decisions-overview.md` — covers architecture, infrastructure, search/retrieval, ingestion, API, and UX decisions in one place, plus cross-team dependencies, Step 0 details, open questions, and roadmap pointer.

**Key pattern:** When consolidating decisions across multiple authors, organize by category (not by author) so the reader can follow a domain thread. Include "what, why, who it impacts" for every decision to make the document actionable.

**Key files:**
- Decisions overview: `docs/plan/decisions-overview.md`
- Decision inbox files: `.squad/decisions/inbox/*.md` (7 files from each team member + 1 consolidated)

### 2026-05-15 — Experiments & Hypotheses Tracking Log

- Created `docs/plan/experiments.md` — living research backlog of 10 experiments.
- Covers: nested chunking behavior (EXP-001), oversized function rate (EXP-002), embedding model comparison (EXP-003), BM25 weight tuning (EXP-004), summary impact on retrieval (EXP-005), and SQLite vs Azure parity (EXP-010).
- Format: research backlog with status tracking. Entries graduate to ADRs or roadmap items once data arrives.
- Kane owns EXP-004/005/010, Parker owns EXP-001/002.
- Decision record merged to `.squad/decisions.md` by Scribe.
