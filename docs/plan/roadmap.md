# Code Search MVP — Roadmap & Sprint Plan

**Owner:** Dallas (TPM)
**Created:** 2026-05-12
**Status:** Draft — pending team review
**PRD Reference:** [docs/prd-code-search-mvp.md](../prd-code-search-mvp.md)

---

## Executive Summary

This roadmap lays out a 10-week MVP plan to deliver a working code search platform that indexes 5–10 public GitHub repos, supports hybrid retrieval (BM25 + vector + RRF), and produces measurable retrieval quality scores (MRR, NDCG@10, Recall@100). The plan is structured around two principles: **prove retrieval quality before investing in infrastructure**, and **local-first development** — the entire system runs locally with a SQLite backend before any Azure resources are required. (Updated 2026-05-13)

The same web UI serves both local experimentation and Azure-deployed usage. A SQLite backend enables immediate pipeline development (no Azure deployment wait), while Azure AI Search provides production-grade search from Phase 2 onward. Pipeline visualization is a new deliverable, phased in starting Phase 2. (Updated 2026-05-13)

---

## Team Roster

| Name | Role | Primary Responsibilities |
|------|------|--------------------------|
| **Ripley** | Dev Lead / Architect | System design, PR review, quality gates |
| **Dallas** | TPM | Roadmap, dependencies, priorities, Azure provisioning |
| **Kane** | Search / Retrieval Engineer | Hybrid search, RRF, reranking, eval harness |
| **Parker** | Data / ML Pipeline Engineer | Repo sync, chunking, summarization, embeddings |
| **Lambert** | Backend / API Engineer | API layer, query interface backend, onboarding |
| **Brett** | Infra / Platform Engineer | Azure IaC (Bicep), monitoring, cost tracking |
| **Ash** | Designer | Search results UX, admin dashboard, eval UI |

---

## Phase Overview

| Phase | Weeks | Theme | Exit Criteria |
|-------|-------|-------|---------------|
| **Step 0** | Week 0 | Infrastructure Foundation | Basic Bicep deploys resource group + core services |
| **Phase 1** | Weeks 1–2 | Retrieval Quality Proof (Local-First) | One repo indexed in SQLite, eval dataset exists, first MRR score (Updated 2026-05-13) |
| **Phase 2** | Weeks 3–5 | Pipeline & Search Buildout + Azure Backend | Full pipeline runs on both SQLite and Azure AI Search, hybrid search working, pipeline visualization UI, eval comparisons (Updated 2026-05-13) |
| **Phase 3** | Weeks 6–8 | Integration & Experimentation | API layer, query UI, A/B comparison workflow operational |
| **Phase 4** | Weeks 9–10 | Hardening & MVP Delivery | 5–10 repos indexed, eval targets hit, demo-ready |

---

## Step 0: Infrastructure Foundation (Week 0)

**Goal:** Prove we can deploy Azure resources via IaC. No application code. Just the shell.

**Owner:** Brett
**Reviewers:** Ripley, Dallas

### Deliverables

- [ ] Basic Bicep template (`infra/main.bicep`) that deploys:
  - Resource Group
  - Azure AI Search (Free or Basic tier)
  - Azure Database for PostgreSQL Flexible Server (B1ms)
  - Azure Blob Storage (Standard LRS)
  - Azure OpenAI resource (for embeddings + summarization)
- [ ] Parameter file for dev environment (`infra/parameters/dev.bicepparam`)
- [ ] Deployment script (`infra/deploy.sh`) — single command to deploy
- [ ] README documenting how to deploy and tear down
- [ ] Successful deployment to a dev subscription (proof screenshot or CI log)

### Why This Is First

The PRD lists Azure AI Search, PostgreSQL, Blob Storage, and AI Foundry/OpenAI as required services. GPU quota requests take weeks. Starting the Bicep skeleton now means:
1. We uncover subscription/quota issues immediately
2. Brett incrementally adds services as the team builds features
3. Azure resources are ready when the team transitions from local-first (SQLite) to Azure backends in Phase 2

> **Note (Updated 2026-05-13):** With the local-first approach, Step 0 is no longer a hard blocker for Phase 1. Parker and Kane can begin pipeline work immediately using the SQLite backend while Brett works on Azure provisioning in parallel. This **accelerates** Phase 1 — no waiting for Azure resources before the first pipeline run.

### Azure Provisioning Timeline

| Resource | Lead Time | Action Required | Owner |
|----------|-----------|-----------------|-------|
| Azure AI Search (Free/Basic) | Minutes | Deploy via Bicep | Brett |
| Azure PostgreSQL Flex (B1ms) | Minutes | Deploy via Bicep | Brett |
| Azure Blob Storage | Minutes | Deploy via Bicep | Brett |
| Azure OpenAI (gpt-4o-mini) | Minutes–Hours | Deploy via Bicep, check model availability in region | Brett |
| Azure AI Foundry (Voyage 3.5) | Hours–Days | Verify model availability, request access if needed | Brett + Dallas |
| GPU Quota (future, post-MVP) | **2–4 weeks** | Submit quota request NOW if self-hosted models are on the roadmap | Dallas |

> **ACTION ITEM (Dallas):** File GPU quota request for Standard_NC-series in target region by end of Week 0, even though it's post-MVP. The lead time is brutal.

---

## Phase 1: Retrieval Quality Proof (Weeks 1–2)

**Goal:** Get one repo indexed end-to-end **locally (SQLite)** and produce the first retrieval quality measurement. This is the single most important phase — if hybrid search doesn't beat keyword search on the eval dataset, we pivot strategy before building more infrastructure. (Updated 2026-05-13)

> **Local-first acceleration (Updated 2026-05-13):** Parker and Kane no longer need to wait for Brett's Azure deployment. SQLite IndexWriter and SQLite Retriever enable immediate pipeline development. Azure AI Search is deferred to Phase 2.

### Week 1: Foundations & Eval Dataset

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| System design document: interfaces, data contracts, repo structure | Ripley | PRD | `docs/plan/architecture.md` |
| **Build evaluation dataset: 100+ query-result pairs** | Kane | Ripley selects initial repos | `eval/dataset.json` |
| Select 3–5 starter repos (small–medium), clone locally | Parker | Ripley's repo selection | Cloned repos in blob/local |
| Implement basic chunker: `fixed_size` strategy | Parker | Ripley's interface spec | Working chunker module |
| Research embedding model options, document tradeoffs | Parker | PRD Section 5.4 | `docs/plan/embedding-research.md` |
| Design search index schema (backend-agnostic) (Updated 2026-05-13) | Kane | Ripley's interface spec | Schema defined (works for both SQLite and Azure AI Search) |
| Extend Bicep with any missing config (RBAC, networking) | Brett | Step 0 complete | Updated `infra/main.bicep` |
| Search results UX wireframes | Ash | PRD Section 5.9 | `docs/plan/ux-wireframes.md` |
| API contract design (OpenAPI spec draft) | Lambert | Ripley's interface spec | `docs/plan/api-design.md` |

> **⚠️ GATE:** The evaluation dataset (100+ queries) MUST exist before ANY model comparison begins. Kane owns this. No exceptions.

### Week 2: First End-to-End Pipeline Run

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| Implement `tree_sitter_function` chunker | Parker | Week 1 `fixed_size` working | Working tree-sitter chunker |
| Implement embedder: OpenAI `text-embedding-3-small` (baseline) | Parker | OpenAI API access (API key, no Azure dependency) (Updated 2026-05-13) | Working embedder module |
| Implement SQLite IndexWriter (local-first) (Updated 2026-05-13) | Parker | Kane's index schema | Chunks + embeddings indexed in SQLite |
| Implement SQLite Retriever (BM25 + vector) (Updated 2026-05-13) | Kane | Parker's SQLite IndexWriter, indexed data | Working local retrieval (BM25 + vector via SQLite) |
| Implement BM25 retriever (`bm25_only`) (Updated 2026-05-13) | Kane | Indexed data from Parker (SQLite) | Working BM25 retrieval (local) |
| Implement vector retriever (`vector_only`) (Updated 2026-05-13) | Kane | Indexed embeddings from Parker (SQLite) | Working vector retrieval (local) |
| Implement basic eval harness (MRR, NDCG@10) | Kane | Eval dataset (Week 1) | First eval scores |
| PostgreSQL schema migration for metadata tables | Lambert | Brett's PostgreSQL deployed | Tables created |
| Eval results UX mockup | Ash | Kane's eval harness spec | Mockup |

**Phase 1 Exit Criteria:**
- [ ] One repo fully indexed (chunks + embeddings in SQLite) (Updated 2026-05-13)
- [ ] Local mode works end-to-end: sync → chunk → embed → index in SQLite → search via SQLite (Updated 2026-05-13)
- [ ] `bm25_only` and `vector_only` retrieval both return results against SQLite backend (Updated 2026-05-13)
- [ ] Eval harness runs against the 100+ query dataset and produces MRR and NDCG@10
- [ ] We have a **number** — even if it's bad, we have a baseline

---

## Phase 2: Pipeline & Search Buildout (Weeks 3–5)

**Goal:** Build the full hybrid pipeline, implement RRF, add summarization, test multiple embedding models.

### Week 3: Hybrid Search, RRF, & Azure Backend

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| Implement `hybrid_rrf` retriever | Kane | BM25 + vector retrievers working (SQLite) | Hybrid search with RRF |
| Implement `passthrough` and `cross_encoder` ranker stubs | Kane | Retriever working | Ranker module |
| Implement Azure AI Search IndexWriter (Updated 2026-05-13) | Parker | Kane's AI Search index schema, Brett's deployed AI Search | Chunks indexed in Azure AI Search |
| Implement Azure AI Search retrievers (BM25 + vector) (Updated 2026-05-13) | Kane | Parker's Azure AI Search IndexWriter | Azure-backed retrieval alongside SQLite |
| Implement summarizer: `none` + `llm_summary` strategies | Parker | Azure OpenAI (gpt-4o-mini) | Summaries generated |
| Implement `summary_vector` embedding path | Parker | Summarizer working | Summary embeddings in index |
| Implement embedding cache (content_hash dedup) | Parker | Embedder working | Cache in PostgreSQL or SQLite |
| Add Voyage 3.5 as second embedding strategy | Parker | AI Foundry access (Brett/Dallas) | Voyage embeddings |
| CLI scaffolding: `codesearch sync`, `codesearch index` | Lambert | Parker's pipeline modules | CLI commands |
| Pipeline visualization UI: basic run controls (Updated 2026-05-13) | Ash + Lambert | Pipeline CLI commands | UI to trigger and monitor pipeline runs |
| Monitoring: pipeline run metrics to structured logs | Brett | Pipeline running | JSON log output |

### Week 4: Eval Comparisons & Model Testing

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| Run eval: BM25 vs. vector vs. hybrid on same dataset | Kane | Hybrid retriever, eval harness | Comparison report |
| Run eval: SQLite vs. Azure AI Search backend comparison (Updated 2026-05-13) | Kane | Both backends operational | Backend parity report |
| Run eval: OpenAI v3-small vs. Voyage 3.5 | Kane | Both embedders in Parker's pipeline | Model comparison report |
| Run eval: with vs. without summaries | Kane | Summarizer working | Summary impact report |
| Implement A/B comparison in eval harness (`--compare`) | Kane | Single eval working | Delta reports |
| Implement `tree_sitter_class` and `hybrid` chunking strategies | Parker | tree-sitter chunker stable | Additional chunkers |
| Query interface backend: `/search` endpoint | Lambert | Kane's retriever as a callable module | API endpoint |
| Iterate UX wireframes based on eval data | Ash | Kane's eval results | Revised wireframes |
| Pipeline visualization UI: run history and status display (Updated 2026-05-13) | Ash + Lambert | Basic pipeline run controls (Week 3) | Pipeline run dashboard |

### Week 5: Reranking & Pipeline Maturity

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| Implement cross-encoder reranking | Kane | Retriever pipeline working | Reranker module |
| Implement `azure_semantic` ranking | Kane | AI Search semantic config (Brett) | Azure semantic ranking |
| Run eval: with vs. without reranking | Kane | Reranker working | Reranking impact report |
| Implement incremental indexing (`--incremental` flag) | Parker | Full indexing stable | Incremental pipeline |
| Summary cache (content_hash + prompt_version dedup) | Parker | Summarizer stable | Cache in PostgreSQL |
| CLI commands: `codesearch eval`, `codesearch query` | Lambert | Kane's eval + retriever | CLI commands |
| Cost tracking dashboard / report | Brett | Pipeline metrics flowing | Cost report |

**Phase 2 Exit Criteria:**
- [ ] Hybrid search (BM25 + vector + RRF) demonstrably outperforms either method alone (PRD Success Criterion #5)
- [ ] At least two embedding models compared with eval scores
- [ ] Reranking tested and impact measured
- [ ] Incremental indexing works
- [ ] Team has data to make an informed embedding model decision
- [ ] Azure AI Search backend operational alongside SQLite — both backends available (Updated 2026-05-13)
- [ ] Both backends produce comparable eval scores (Updated 2026-05-13)
- [ ] Basic pipeline visualization UI allows triggering and monitoring pipeline runs (Updated 2026-05-13)

---

## Phase 3: Integration & Experimentation (Weeks 6–8)

**Goal:** Build the query interface, complete the CLI, enable the full experiment workflow from PRD Section 10.

### Week 6: Query Interface & API

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| Query interface: search page with results, filters, strategy selector, backend toggle (local/Azure) (Updated 2026-05-13) | Ash + Lambert | API endpoint, UX wireframes | Working search UI (same UI for local and Azure) |
| Relevance feedback UI (thumbs up/down → eval dataset) | Ash + Kane | Search UI, eval dataset format | Feedback loop |
| API: filter controls (repo, language, file path prefix) | Lambert | Kane's filter support | API filters |
| Implement `codesearch serve` (web server) | Lambert | Query interface | CLI serve command |
| Scale indexing to 3–5 repos | Parker | Incremental indexing stable | Multi-repo index |
| Bicep updates for any new services needed | Brett | Team requests | Updated IaC |

### Week 7: Side-by-Side Comparison & Full Eval

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| Side-by-side comparison UI | Ash + Lambert | Search UI working | A/B comparison view |
| Pipeline visualization UI: full pipeline DAG view with stage status (Updated 2026-05-13) | Ash + Lambert | Pipeline run dashboard (Phase 2) | Visual pipeline graph |
| Expand-in-context: show surrounding lines for results | Lambert | Index has line number data | Context expansion |
| Query history log | Lambert | Search API | Query log |
| Full experiment workflow test (PRD Section 10) | Kane + Parker | All pipeline + eval pieces | End-to-end validation |
| `codesearch stats` and `codesearch config validate` CLI | Lambert | Pipeline metadata | CLI commands |
| Observability: per-query latency breakdown | Brett | API instrumented | Latency metrics |

### Week 8: Experiment Sprint

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| Run 3+ full experiments with different configurations | Kane + Parker | Full pipeline operational | Experiment results |
| Document winning configuration with evidence | Kane | Experiment results | Recommendation doc |
| Expand eval dataset using relevance feedback | Kane | Feedback UI working | Expanded dataset |
| Performance tuning (batch sizes, caching, parallelism) | Parker + Brett | Pipeline stable | Tuned pipeline |

**Phase 3 Exit Criteria:**
- [ ] Query interface is usable for manual search and feedback
- [ ] Full experiment workflow (PRD Section 10) works end-to-end
- [ ] 3+ experiments completed with documented results
- [ ] Team has a recommended pipeline configuration backed by data

---

## Phase 4: Hardening & MVP Delivery (Weeks 9–10)

**Goal:** Index all target repos, hit eval targets, polish for demo.

### Week 9: Scale & Polish

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| Index 5–10 repos (small, medium, large per PRD) | Parker | Pipeline stable at scale | Full index |
| Run final eval with winning configuration | Kane | All repos indexed | Final eval report |
| Eval target check: MRR ≥ 0.7 | Kane | Final eval | Go/no-go for demo |
| API hardening: error handling, timeouts, input validation | Lambert | API feature-complete | Hardened API |
| Admin dashboard with index stats, eval trends | Ash + Brett | Metrics flowing | Dashboard |
| Documentation: setup guide, experiment guide, architecture | All | Everything | `docs/` |

### Week 10: MVP Delivery

| Task | Owner | Dependencies | Deliverable |
|------|-------|-------------|-------------|
| End-to-end demo preparation | All | Everything working | Demo script |
| Final cleanup, code review, README | Ripley | All PRs merged | Clean repo |
| Cost report: actual vs. estimated | Brett | Full run data | Cost analysis |
| Retrospective & post-MVP planning | Dallas | MVP complete | Retro notes |

**MVP Exit Criteria (from PRD Section 3):**
- [ ] 5–10 public repos fully indexed
- [ ] 100+ query eval dataset produces MRR, NDCG@10, Recall@100 automatically
- [ ] Any pipeline component can be swapped and re-evaluated
- [ ] Query interface works for search, inspection, and relevance feedback
- [ ] Hybrid search outperforms either method alone on the eval dataset
- [ ] Local mode works end-to-end: sync → chunk → embed → index in SQLite → search via SQLite (Updated 2026-05-13)
- [ ] Both SQLite and Azure AI Search backends produce comparable eval scores (Updated 2026-05-13)
- [ ] Pipeline visualization UI displays pipeline stages and run status (Updated 2026-05-13)

---

## Critical Path

```
(Updated 2026-05-13 — Local-first removes Brett as Phase 1 blocker)

Phase 1 (LOCAL-FIRST — no Azure dependency):
  ├── Parker: chunker + embedder + SQLite IndexWriter (immediate start)
  │     │
  │     ▼
  │   Parker: chunks + embeddings in SQLite ──────────┐
  │                                                    │
  ├── Kane: eval dataset (100+ queries) ──────────────┤
  │                                                    │
  │                                                    ▼
  │                                          Kane: first eval scores (SQLite)
  │
  └── Brett: Bicep deployment (parallel, feeds Phase 2)

Phase 2 (Azure backend comes online):
  ├── Parker: Azure AI Search IndexWriter (needs Brett's AI Search)
  │     │
  │     ▼
  │   Kane: Azure AI Search retrievers ──┐
  │                                       │
  │   Kane: hybrid search + RRF ──────────┤
  │                                       │
  │   Kane: backend parity eval ──────────┤
  │                                       │
  │                                       ▼
  │                             Kane: reranking
  │                                       │
  │                                       ▼
  │                  Lambert: API wrapping Kane's retriever
  │                                       │
  │                                       ▼
  │                  Ash + Lambert: query interface + pipeline viz
  │
  └── Brett: monitoring + cost tracking (parallel, not blocking)
```

**The critical chain is (Updated 2026-05-13):** Parker's local pipeline (SQLite) → Kane's local retrieval + eval → Azure backend (Phase 2) → Lambert's API → Ash's UI

**What changed:** Brett's Bicep is no longer on the Phase 1 critical path. Parker and Kane can start immediately with SQLite. Brett's Azure deployment is needed by Phase 2 Week 3 when the Azure AI Search backend comes online.

**The critical prerequisite is:** Kane's eval dataset. Without it, model comparisons are vibes not data.

---

## Dependency Matrix

| Depends On ↓ / Needed By → | Parker | Kane | Lambert | Brett | Ash |
|-----------------------------|--------|------|---------|-------|-----|
| **Brett** (Azure resources) | OpenAI, Blob (Phase 1: none — SQLite is local) (Updated 2026-05-13) | AI Search (Phase 2+) | PostgreSQL (Phase 2+, SQLite locally) | — | — |
| **Ripley** (design docs) | Interface specs | Interface specs | API contract | — | — |
| **Parker** (indexed data) | — | Needs chunks + embeddings to search | — | Metrics from pipeline | — |
| **Kane** (retriever) | — | — | Wraps retriever in API | — | Results format |
| **Kane** (eval dataset) | — | — | — | — | — |
| **Lambert** (API) | — | — | — | — | Consumes API for UI |

---

## Risk Register

| # | Risk | Likelihood | Impact | Mitigation | Owner |
|---|------|-----------|--------|------------|-------|
| R1 | **Team builds infra before proving retrieval quality** | High | Critical | Phase 1 forces a quality measurement before expanding. No API, no UI until we have a number. | Dallas |
| R2 | **Eval dataset is built too late or too shallow** | High | Critical | Eval dataset is a Week 1 deliverable with a hard gate. Kane cannot proceed to model comparison without it. | Dallas + Kane |
| R3 | **GPU quota delay blocks self-hosted models** | Medium | Medium | File quota request in Week 0. MVP uses API-based models (Voyage via API, OpenAI via Azure). GPU is post-MVP. | Dallas + Brett |
| R4 | **Azure OpenAI model availability in target region** | Medium | High | Brett validates model availability during Step 0 Bicep deployment. Have fallback region. | Brett |
| R5 | **Embedding costs exceed budget at scale** | Medium | Medium | Start with small repos. Use embedding cache aggressively. `text-embedding-3-small` as budget baseline. | Parker + Brett |
| R6 | **tree-sitter grammar coverage gaps for target languages** | Low | Medium | `hybrid` chunking strategy falls back to `fixed_size` for unsupported languages. | Parker |
| R7 | **Hybrid search doesn't outperform baselines** | Low | Critical | This is what we're testing. If it fails, we learn that in Phase 1 with one repo, not Phase 4 with ten. | Kane |
| R8 | **Parker's pipeline output doesn't match Kane's expected input** | Medium | High | Ripley's Week 1 interface spec defines the contract. Both Parker and Kane implement to it. | Ripley |
| R9 | **Scope creep toward production features** | Medium | Medium | PRD Section 2 explicitly excludes auth, multi-tenancy, SLAs. Dallas enforces scope. | Dallas |
| R10 | **SQLite search quality differs from Azure AI Search** (Updated 2026-05-13) | Medium | High | SQLite FTS5 BM25 and brute-force vector search may produce different scores than Azure AI Search HNSW. The eval harness must run identical queries against both backends and flag score divergence. Acceptable delta TBD (suggest ≤5% MRR difference). | Kane + Parker |

---

## Key Decisions Pending

| Decision | Needed By | Owner | Stakeholders |
|----------|-----------|-------|-------------|
| Primary embedding model (Voyage 3.5 vs. OpenAI v3-large vs. Jina) | End of Week 4 | Kane (data), Ripley (decision) | Parker, Brett (cost) |
| Chunking strategy default | End of Week 4 | Kane (data), Ripley (decision) | Parker |
| Whether to invest in LLM summarization vs. skip it | End of Week 5 | Kane (data), Ripley (decision) | Parker, Brett (cost) |
| Cross-encoder model for reranking | End of Week 5 | Kane (data), Ripley (decision) | — |
| Query interface framework (React vs. server-rendered) | End of Week 3 | Ash (proposal), Ripley (decision) | Lambert |
| SQLite search quality threshold vs. Azure AI Search (Updated 2026-05-13) | End of Week 4 | Kane (data), Ripley (decision) | Parker, Dallas |
| Pipeline visualization scope for MVP (Updated 2026-05-13) | End of Week 3 | Ash (proposal), Ripley (decision) | Lambert, Dallas |

---

## Weekly Checkpoints

Every week, the team answers three questions:

1. **What is the current MRR / NDCG@10?** (Starting Week 2)
2. **What experiment ran this week and what did we learn?**
3. **What is blocked?**

If we can't answer question 1 by end of Week 2, something is wrong and we stop to fix it.

---

## Sprint Summary (Week-by-Week)

| Week | Theme | Key Deliverables |
|------|-------|-----------------|
| **W0** | Infra Foundation | Bicep deploys core Azure resources |
| **W1** | Foundations | Design docs, eval dataset (100+ queries), first chunker, repos selected |
| **W2** | First Pipeline Run (Local) | One repo indexed in SQLite, BM25 + vector search (local), first eval scores (Updated 2026-05-13) |
| **W3** | Hybrid Search + Azure Backend | RRF, Azure AI Search IndexWriter + retrievers, summarizer, Voyage 3.5, embedding cache, pipeline viz basic UI (Updated 2026-05-13) |
| **W4** | Model Comparison | BM25 vs. vector vs. hybrid eval, embedding model comparison, SQLite vs. Azure AI Search backend parity eval (Updated 2026-05-13) |
| **W5** | Reranking | Cross-encoder, Azure semantic, reranking eval, incremental indexing |
| **W6** | Query Interface | Search UI, relevance feedback, multi-repo |
| **W7** | Full Workflow | Side-by-side comparison, pipeline visualization DAG view, experiment workflow validated (Updated 2026-05-13) |
| **W8** | Experiment Sprint | 3+ experiments, winning config documented |
| **W9** | Scale & Polish | 5–10 repos indexed, final eval, admin dashboard |
| **W10** | MVP Delivery | Demo, docs, retro |

---

*This roadmap is a living document. It will be updated weekly based on what we learn. The dates are targets, not commitments — but the sequencing (quality proof before infra investment) is non-negotiable.*
