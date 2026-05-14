# Ash — History

## Project Context

**Project:** code-search — A code search system with embedding pipelines, vector search, hybrid retrieval, and Azure infrastructure.
**User:** Drew Robbins
**Role:** Designer — search results UX, relevance feedback, admin dashboard, onboarding UI

## Learnings

### 2026-05-12 — UX Design Doc Created

- Created `docs/plan/ux-design.md` covering query interface, result cards, feedback, compare mode, admin dashboard.
- **Tech choice:** React SPA with Vite + Shiki for syntax highlighting + Tailwind CSS. Served as static files from FastAPI. Rationale: syntax highlighting drives the React decision — server-side highlighting is painful and we'd need JS anyway for interactive features (expand-in-context, side-by-side compare).
- **Key dependency identified:** Need `GET /api/chunk/{chunk_id}/context` endpoint from Lambert for expand-in-context feature. Not in his current API doc.
- **Design principle:** Show the machine. Unlike consumer search, expose scores, retriever sources, latency breakdowns. This is how the team evaluates retrieval quality.
- **Feedback design:** 3-level scale (irrelevant/relevant/highly relevant), no marginal for MVP. One-click, no modals. localStorage for user name attribution.
- **Compare mode:** Pure frontend concern — two parallel API calls, side-by-side rendering. No backend comparison logic needed.
- **Admin dashboard:** Read-only for MVP. All data from `GET /api/stats`. No repo onboarding, no config editing, no pipeline control.

### 2026-05-13 — Pipeline Visualization & Mode Switcher UX Added

- Updated `docs/plan/ux-design.md` with five new sections per Drew's request: Pipeline Visualization, Local/Azure Mode Switcher, Unified Navigation, Pipeline Configuration Panel, Pipeline Run Progress View.
- **Unified nav:** Replaced ad-hoc Admin link with persistent 4-tab nav bar (Search, Pipeline, Experiments, Admin). This structures the app around the two core workflows: searching and pipeline experimentation.
- **Pipeline viz:** Horizontal flow diagram (Repo Sync → Chunker → Summarizer → Embedder → Index Writer) with per-stage strategy selectors. Each stage is a config card with strategy dropdown and strategy-specific fields. This moves pipeline config from CLI-only YAML editing into the UI.
- **Mode switcher:** Header badge showing Local (SQLite) vs Azure AI Search. Switching modes disables vector-dependent strategies in the search interface. Stored in localStorage.
- **Progress view:** Real-time stage metrics, overall progress bar, estimated time remaining, live log panel with auto-scroll and error filtering.
- **New API dependencies identified:** 5 new endpoints needed from Lambert — `POST /api/pipeline/run`, `GET /api/pipeline/status`, `GET /api/pipeline/logs`, `POST /api/pipeline/cancel`, `GET /api/pipeline/strategies`. These are significant new backend work.
- **Key design decision:** Polling (2-3s) for pipeline progress over WebSocket for MVP simplicity. WebSocket is a Phase 4 enhancement.
- **Phasing impact:** Added Phase 3.5 (Weeks 7-9) for pipeline UI work, between the existing Phase 3 and Phase 4.
