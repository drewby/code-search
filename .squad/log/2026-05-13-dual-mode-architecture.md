# Session Log: Dual-Mode Architecture

**Date:** 2026-05-13
**Requested by:** Drew Robbins

## Summary

Drew requested a local-first architecture with SQLite backend, pipeline visualization UI, and a unified web app that runs in both local and Azure modes. All 6 agents updated their respective plan documents.

## New ADRs

- **ADR-005 — Dual Storage Backend:** Azure AI Search + SQLite behind shared protocol interfaces. SQLite uses FTS5 + sqlite-vec for fully offline operation.
- **ADR-006 — Unified Application:** One React + FastAPI codebase runs in both local and Azure modes. Backend selection via configuration only.
- **ADR-007 — Interactive Pipeline Visualization:** Web UI with visual pipeline stages, strategy pickers, live SSE progress, and run controls.

## Agent Updates

| Agent | Role | Changes |
|-------|------|---------|
| Ripley | Architect | Added ADR-005, ADR-006, ADR-007 to architecture.md; updated decisions-overview.md |
| Ash | Designer | Pipeline visualization, mode switcher, 4-tab navigation in ux-design.md |
| Lambert | Backend | Dual storage backend, pipeline control API, local mode in api-backend.md |
| Kane | Search | SQLite backend (FTS5 + sqlite-vec), manual RRF in search-retrieval.md |
| Parker | Pipeline | Interactive mode, EventSink protocol, dual IndexWriter in ingestion-pipeline.md |
| Dallas | TPM | Local-first phasing, updated critical path in roadmap.md |

## Key Architectural Shifts

- Phase 1 no longer depends on Azure deployment (SQLite-first)
- Azure AI Search deferred to Phase 2 Week 3
- Pipeline UI phased: basic controls (Week 3) → run history (Week 4) → full DAG (Week 7)
- Eval harness must compare both backends (≤5% MRR delta target)
