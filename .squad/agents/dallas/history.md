# Dallas — History

## Project Context

**Project:** code-search — A code search system with embedding pipelines, vector search, hybrid retrieval, and Azure infrastructure.
**User:** Drew Robbins
**Role:** TPM — roadmap, cross-team dependencies, Azure provisioning, sprint priorities

## Learnings

### 2026-05-12 — Initial Roadmap Created
- Created 10-week MVP roadmap at `docs/plan/roadmap.md` with Step 0 (Bicep infra) through Phase 4 (MVP delivery).
- Key structural decision: Phase 1 forces a retrieval quality measurement (MRR/NDCG) before any API or UI work begins. This prevents the team from building infra before proving search quality.
- Eval dataset (100+ queries) is a hard gate at Week 1 — no model comparisons without it.
- Critical path: Brett's Bicep → Parker's pipeline → Kane's retrieval → Lambert's API → Ash's UI.
- GPU quota request should be filed in Week 0 even though self-hosted models are post-MVP (2-4 week lead time).
- Brett's Step 0 Bicep deploys: Resource Group, AI Search, PostgreSQL Flex, Blob Storage, Azure OpenAI.
- Drew wants a basic Bicep script as the very first deliverable to prove deployability.
- Key file paths: `docs/plan/roadmap.md`, `docs/prd-code-search-mvp.md`

### 2026-05-13 — Local-First Scope Change (Roadmap Updated)
- Drew requested a major scope change: the system must work completely locally with SQLite backend (no Azure dependency for Phase 1).
- SQLite IndexWriter and Retriever added to Phase 1 — this **accelerates** Phase 1 because Parker and Kane no longer wait for Brett's Azure deployment.
- Azure AI Search backend deferred to Phase 2 Week 3 (when Azure resources are available).
- Pipeline visualization UI is a new deliverable: basic run controls in Phase 2, full DAG view in Phase 3.
- Critical path changed: Brett's Bicep is no longer on the Phase 1 critical path. Parker starts immediately with SQLite.
- New risk R10: SQLite search quality may differ from Azure AI Search. Eval harness must compare both backends.
- Exit criteria updated: local mode end-to-end, both backends produce comparable eval scores, pipeline viz UI.
- New pending decisions: SQLite quality threshold vs. Azure AI Search, pipeline visualization MVP scope.
- Same web UI serves both local and Azure-deployed usage.
- The dependency matrix softened: Brett's Azure resources are only needed from Phase 2+, not Phase 1.
