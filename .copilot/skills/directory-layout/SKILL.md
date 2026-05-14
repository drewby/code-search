---
name: "directory-layout"
description: "Directory structure conventions for the code-search project. Where to put source code, tests, docs, infra, configs, and tooling."
domain: "project-structure, conventions"
confidence: "high"
license: MIT
---

# Directory Layout

Where files go in this project. Follow these conventions when creating new files or directories.

---

## Top-Level Structure

```
code-search/
├── src/                  # All application code (Python + React)
├── apphost/              # Aspire AppHost (TypeScript) — orchestration
├── tests/                # All tests (unit, integration, fixtures)
├── docs/                 # Documentation — PRD, plan docs, ADRs
├── infra/                # Azure IaC (Bicep templates + parameters)
├── configs/              # Pipeline configuration YAML files
├── eval/                 # Evaluation datasets and results
├── data/                 # Runtime data (gitignored — SQLite DBs, repo clones)
├── .copilot/             # Copilot skills and MCP config
├── .squad/               # Squad team state (agents, decisions, casting)
├── .github/              # GitHub workflows and agents
├── .devcontainer/        # Dev container configuration
```

---

## `src/` — Application Code

Python source lives under `src/codesearch/`. The React frontend lives under `src/frontend/`.

```
src/
├── codesearch/           # Python package (installable)
│   ├── __init__.py
    ├── cli.py                # click CLI entrypoint (codesearch sync|index|eval|query|serve)
    ├── config.py             # YAML config loader + validation
    ├── models.py             # Shared dataclasses (Chunk, Summary, ScoredChunk, etc.)
    ├── pipeline.py           # Pipeline orchestrator + EventSink
    ├── db.py                 # PostgreSQL connection + cache (Azure mode)
    ├── local_db.py           # SQLite metadata + cache (local mode)
    ├── sync/                 # Repo sync (git clone, pull, diff)
    ├── chunkers/             # Chunking strategies (tree-sitter, fixed-size, etc.)
    ├── summarizers/          # Summarization strategies (LLM, docstring, none)
    ├── embedders/            # Embedding strategies (OpenAI, Voyage, custom)
    ├── index/                # Index writers (Azure AI Search, SQLite)
    ├── search/               # Retrievers + rankers (Azure, SQLite, RRF)
    ├── eval/                 # Eval harness + metrics (MRR, NDCG)
    └── server/               # FastAPI app, routes, SSE endpoints
└── frontend/             # React SPA (Vite + TypeScript)
    ├── package.json
    ├── vite.config.ts
    ├── tsconfig.json
    ├── src/              # React source (components, hooks, api client)
    └── public/           # Static assets
```

**Rules:**
- Each pipeline stage directory has a `base.py` (Protocol), `__init__.py` (registry dict), and strategy implementations.
- New strategies go in the appropriate stage directory. Add one line to the registry in `__init__.py`.
- Server routes go in `server/`. One file per route group (query, eval, pipeline, backend).
- Never put application code outside `src/`.

---

## `src/frontend/` — React SPA

The frontend is a Vite + React + TypeScript SPA nested under `src/`.

```
src/frontend/
├── package.json
├── vite.config.ts
├── tsconfig.json
├── src/
│   ├── App.tsx
│   ├── main.tsx
│   ├── components/       # React components (SearchView, ResultCard, PipelineViz, etc.)
│   ├── hooks/            # Custom hooks (usePipelineRun, useBackends)
│   └── api/              # API client (fetch wrappers for FastAPI backend)
└── public/               # Static assets
```

**Rules:**
- Vite builds to `src/frontend/dist/`. FastAPI serves this from `/static` in production.
- No backend logic in the frontend. All data comes from `/api/*` endpoints.
- Environment-dependent config (API URLs) comes from service discovery, not baked-in env vars.

---

## `apphost/` — Aspire AppHost

```
apphost/
├── apphost.ts            # Composition root — registers Python + Vite resources
├── package.json          # Aspire TS AppHost dependencies
└── tsconfig.json
```

Plus `aspire.config.json` at the repo root pointing to `apphost/apphost.ts`.

**Rules:**
- The AppHost is TypeScript (not C#) — no .NET application code in this project.
- The AppHost only registers resources and wires dependencies. No business logic.
- Environment-specific config goes in Aspire parameters, not hardcoded in `apphost.ts`.

---

## `tests/` — All Tests

```
tests/
├── unit/                 # Fast, isolated tests — no external services
│   ├── test_chunkers.py
│   ├── test_embedders.py
│   ├── test_retriever.py
│   └── ...
├── integration/          # Tests that hit real services (SQLite, Azure AI Search)
│   ├── test_pipeline_local.py
│   ├── test_search_sqlite.py
│   └── ...
└── fixtures/             # Shared test data (sample files, mock configs)
    ├── sample_repo/
    ├── sample_chunks.json
    └── test_config.yaml
```

**Rules:**
- Unit tests mirror `src/codesearch/` structure. `test_chunkers.py` tests `src/codesearch/chunkers/`.
- Integration tests can use the local SQLite backend. Tests that require Azure should be marked and skippable.
- Fixtures go in `tests/fixtures/`. Never commit large binary files here.
- Test files are named `test_*.py`. pytest discovers them automatically.

---

## `docs/` — Documentation

```
docs/
├── prd-code-search-mvp.md              # Product requirements document
└── plan/
    ├── architecture.md                  # System design, ADRs, tech stack (Ripley)
    ├── roadmap.md                       # Sprint plan, phasing, dependencies (Dallas)
    ├── search-retrieval.md              # Search pipeline design (Kane)
    ├── ingestion-pipeline.md            # Ingestion pipeline design (Parker)
    ├── api-backend.md                   # API layer design (Lambert)
    ├── infrastructure.md                # Azure infra plan (Brett)
    ├── aspire-integration.md            # Aspire orchestration design (Brett)
    ├── ux-design.md                     # UI/UX design (Ash)
    └── decisions-overview.md            # Consolidated decisions (Ripley)
```

**Rules:**
- The PRD lives at `docs/prd-*.md`. One PRD per product.
- Plan docs live in `docs/plan/`. One per team member's domain.
- ADRs are inline in `docs/plan/architecture.md`, not separate files.
- Don't create docs that duplicate what's in plan docs. Update the existing plan doc instead.

---

## `infra/` — Azure Infrastructure as Code

```
infra/
├── main.bicep            # Step 0 foundation (all core resources)
├── main.bicepparam       # Default dev parameters
├── modules/              # Modular Bicep templates (when main.bicep grows)
│   ├── search.bicep
│   ├── postgres.bicep
│   └── ...
└── parameters/           # Environment-specific parameter files
    ├── dev.bicepparam
    └── prod.bicepparam
```

**Rules:**
- Bicep only (not Terraform) — decided in architecture doc.
- `main.bicep` is the single entry point. Factor into `modules/` when it exceeds ~200 lines.
- Parameter files per environment. Secrets reference Key Vault or env vars, never hardcoded.
- Deploy command is always: `az deployment group create -g <rg> -f infra/main.bicep -p infra/<env>.bicepparam`

---

## `configs/` — Pipeline Configuration

```
configs/
├── default.yaml          # Default pipeline config (Azure mode)
├── local-default.yaml    # Local mode config (SQLite + console embedder)
└── experiments/           # One YAML per experiment variation
    ├── voyage35-treesitter-hybrid.yaml
    ├── openai-v3-fixed-size.yaml
    └── ...
```

**Rules:**
- One YAML file = one complete pipeline configuration (chunker + embedder + retriever + ranker + index target).
- Secrets use `${ENV_VAR}` interpolation, never plaintext.
- Experiment configs go in `configs/experiments/`. Name them descriptively.

---

## `eval/` — Evaluation Data

```
eval/
├── dataset.json          # Curated eval query-result pairs (100+ queries)
└── results/              # Eval run outputs (one JSON per run, timestamped)
    ├── 2026-05-14_hybrid-rrf-voyage35.json
    └── ...
```

**Rules:**
- `dataset.json` is the canonical evaluation dataset. Kane owns it.
- Results are append-only. Never delete previous eval runs — they're the experiment history.
- Results filenames include date and config identifier for traceability.

---

## `data/` — Runtime Data (Gitignored)

```
data/
├── index.db              # SQLite search index (created at runtime)
├── repos/                # Cloned Git repos (per repo_id subdirectory)
└── cache/                # Local caches (if not using SQLite)
```

**Rules:**
- Everything in `data/` is gitignored. It's created at runtime.
- The SQLite database lives here in local mode.
- Cloned repos live in `data/repos/<repo_id>/`.

---

## `.copilot/` — Copilot Configuration

```
.copilot/
├── mcp-config.json       # MCP server configuration
└── skills/               # Copilot skills (reusable knowledge)
    ├── aspire/SKILL.md
    ├── observability/SKILL.md
    ├── directory-layout/SKILL.md   # ← this file
    └── ...
```

**Rules:**
- One directory per skill. Each contains a `SKILL.md` and optional reference files.
- Skills are committed to the repo — they're shared team knowledge.

---

## `.squad/` — Squad Team State

```
.squad/
├── team.md               # Roster
├── routing.md            # Work routing rules
├── decisions.md          # Decision log (append-only)
├── agents/               # Per-agent charter + history
├── casting/              # Name assignment state
└── decisions/inbox/      # Pending decisions (merged by Scribe)
```

**Rules:**
- Managed by Squad coordinator and Scribe. Don't manually edit.
- `decisions.md` is append-only. Scribe merges inbox entries.
- Agent history files are per-agent. Agents only write their own.

---

## Quick Reference: "Where does this go?"

| I'm creating... | Put it in... |
|-----------------|-------------|
| A new chunking strategy | `src/codesearch/chunkers/my_strategy.py` |
| A new API endpoint | `src/codesearch/server/` (new route file or existing) |
| A new React component | `src/frontend/src/components/` |
| A unit test | `tests/unit/test_<module>.py` |
| An integration test | `tests/integration/test_<feature>.py` |
| A Bicep module | `infra/modules/<resource>.bicep` |
| An experiment config | `configs/experiments/<descriptive-name>.yaml` |
| A design document | `docs/plan/<domain>.md` (update existing or create new) |
| A Copilot skill | `.copilot/skills/<name>/SKILL.md` |
| Test fixtures | `tests/fixtures/` |
| Eval queries | `eval/dataset.json` (append to existing) |
