# API & Backend Design

**Author:** Lambert (Backend / API Engineer)
**Date:** 2026-05-12
**Status:** Draft — pending team review
**PRD Reference:** [docs/prd-code-search-mvp.md](../prd-code-search-mvp.md)
**Architecture Reference:** [docs/plan/architecture.md](architecture.md)
**Roadmap Reference:** [docs/plan/roadmap.md](roadmap.md)

---

## 1. MVP Scope Clarification

The PRD (Section 2) is explicit: **no auth, no multi-tenancy, no permissions, no RBAC for the MVP.** This is an internal experimentation tool running against public GitHub repos. The API layer reflects that — no tokens, no tenant headers, no ACL filtering. Every endpoint is open.

What the MVP API does:

- Accepts search queries and passes them to Kane's retrieval pipeline
- Serves the query interface web UI (Ash's React frontend)
- Exposes eval harness operations (trigger runs, read results)
- Provides index and pipeline statistics
- Collects relevance feedback for the eval dataset
- Stores query history in PostgreSQL

What the MVP API does NOT do:

- Authentication or authorization
- Tenant isolation or permission filtering
- Rate limiting (single-user, internal tool)
- Webhook registration for repo ingestion
- Background job queuing (CLI triggers pipelines directly)

See **Section 8** for post-MVP notes on auth/permissions/multi-tenancy.

---

## 2. API Design

### 2.1 Framework

**FastAPI** on **Uvicorn**, as decided in the architecture doc (ADR-001). FastAPI gives us:

- Automatic OpenAPI spec generation at `/docs`
- Pydantic request/response validation
- Async support if we need it later (MVP is sync)
- Clean dependency injection for the retrieval pipeline

The `codesearch serve` CLI command starts the FastAPI server. All other CLI commands (`sync`, `index`, `eval`, `query`) invoke pipeline functions directly without the server.

### 2.2 Endpoint Summary (Updated 2026-05-13)

| Method | Path | Purpose | Phase |
|--------|------|---------|-------|
| `POST` | `/api/query` | Execute a search query | Phase 2 (Week 4) |
| `GET` | `/api/results/{query_id}` | Retrieve cached query results | Phase 3 (Week 7) |
| `GET` | `/api/stats` | Index and pipeline statistics | Phase 3 (Week 7) |
| `POST` | `/api/eval/run` | Trigger an evaluation run | Phase 3 (Week 6) |
| `GET` | `/api/eval/results/{run_id}` | Get evaluation run results | Phase 3 (Week 6) |
| `POST` | `/api/feedback` | Submit relevance feedback | Phase 3 (Week 6) |
| `GET` | `/api/query-history` | List recent queries | Phase 3 (Week 7) |
| `GET` | `/api/config/validate` | Validate pipeline config | Phase 3 (Week 7) |
| `GET` | `/api/config/backends` | List available backends and connection status | Phase 2 (Week 4) |
| `POST` | `/api/pipeline/run` | Trigger a pipeline run with configuration | Phase 3 (Week 7) |
| `GET` | `/api/pipeline/status` | Get current pipeline run status/progress | Phase 3 (Week 7) |
| `GET` | `/api/pipeline/stages` | List available strategies per stage | Phase 3 (Week 7) |
| `GET` | `/api/pipeline/events` | SSE stream for real-time pipeline progress | Phase 3 (Week 7) |
| `GET` | `/health` | Health check (liveness) | Phase 2 (Week 4) |
| `GET` | `/ready` | Readiness check (dependencies) | Phase 2 (Week 4) |

### 2.3 Query API — `POST /api/query` (Updated 2026-05-13)

The primary endpoint. Accepts a search query, runs it through Kane's retrieval pipeline, and returns ranked results. **Works identically regardless of which backend is active.** The `strategy.backend` field selects which index to search; the response shape is always the same.

**Request:**

```json
{
  "query": "function that validates email addresses",
  "filters": {
    "repo_id": "flask",
    "language": "python",
    "file_path_prefix": "src/"
  },
  "strategy": {
    "retriever": "hybrid_rrf",
    "ranker": "cross_encoder",
    "backend": "azure_ai_search"
  },
  "top_k": 10
}
```

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `query` | string | yes | — | Search query text (1–500 chars) |
| `filters.repo_id` | string | no | null | Filter results to a single repo |
| `filters.language` | string | no | null | Filter by programming language |
| `filters.file_path_prefix` | string | no | null | Filter by file path prefix |
| `strategy.retriever` | string | no | from config | Override retrieval strategy |
| `strategy.ranker` | string | no | from config | Override ranking strategy |
| `strategy.backend` | string | no | from config | Override index backend (`azure_ai_search` or `sqlite_vec`) |
| `top_k` | integer | no | 10 | Number of results to return (1–100) |

**Response:**

```json
{
  "query_id": "q_abc123",
  "query": "function that validates email addresses",
  "results": [
    {
      "chunk_id": "a1b2c3",
      "repo_id": "flask",
      "file_path": "src/utils/validation.py",
      "language": "python",
      "content": "def validate_email(email: str) -> bool:\n    ...",
      "summary": "Validates an email address using regex pattern matching.",
      "start_line": 42,
      "end_line": 58,
      "parent_scope": "module",
      "node_type": "function_definition",
      "scores": {
        "retrieval_score": 0.82,
        "rerank_score": 0.91,
        "final_score": 0.91
      },
      "retrieval_source": "bm25+vector",
      "reranker_used": "cross_encoder"
    }
  ],
  "metadata": {
    "total_results": 10,
    "retriever_strategy": "hybrid_rrf",
    "ranker_strategy": "cross_encoder",
    "latency": {
      "embed_ms": 45,
      "retrieve_ms": 120,
      "rerank_ms": 180,
      "total_ms": 350
    }
  }
}
```

**Implementation notes:**

- The API wraps Kane's `Retriever.retrieve()` → `Ranker.rank()` pipeline. I call it; I don't own the retrieval logic.
- `query_id` is generated server-side (UUID) and used to cache results and link feedback.
- Strategy overrides let the query UI's strategy selector work — the user picks a retriever/ranker from a dropdown, and the API passes it through.
- Query text is validated: non-empty, max 500 chars, stripped of control characters.
- Filters are translated to Azure AI Search OData filter expressions by Kane's retriever.

**Pydantic models:**

```python
class QueryFilters(BaseModel):
    repo_id: str | None = None
    language: str | None = None
    file_path_prefix: str | None = None

class StrategyOverride(BaseModel):
    retriever: str | None = None
    ranker: str | None = None
    backend: str | None = None  # "azure_ai_search" or "sqlite_vec" (Updated 2026-05-13)

class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    filters: QueryFilters = QueryFilters()
    strategy: StrategyOverride = StrategyOverride()
    top_k: int = Field(default=10, ge=1, le=100)

class ChunkResult(BaseModel):
    chunk_id: str
    repo_id: str
    file_path: str
    language: str
    content: str
    summary: str | None
    start_line: int
    end_line: int
    parent_scope: str | None
    node_type: str | None
    scores: dict
    retrieval_source: str
    reranker_used: str

class QueryResponse(BaseModel):
    query_id: str
    query: str
    results: list[ChunkResult]
    metadata: dict
```

### 2.4 Results API — `GET /api/results/{query_id}`

Returns cached results for a previous query. Used by the query UI to reload results without re-executing the search.

**Response:** Same `QueryResponse` shape as the query endpoint.

**Storage:** Query results are cached in PostgreSQL (see `query_history` table in Section 5). Results are stored as JSONB. No TTL for the MVP — this is an experimentation tool, not a cache management problem.

### 2.5 Stats API — `GET /api/stats`

Returns index and pipeline statistics. Backs the `codesearch stats` CLI command and any admin dashboard.

**Response:**

```json
{
  "repos": {
    "total": 5,
    "indexed": 4,
    "pending": 1,
    "repos": [
      {
        "repo_id": "flask",
        "url": "https://github.com/pallets/flask",
        "branch": "main",
        "last_indexed_sha": "abc123",
        "last_indexed_at": "2026-05-10T14:30:00Z",
        "status": "indexed"
      }
    ]
  },
  "index": {
    "total_chunks": 15230,
    "total_files": 842,
    "languages": {"python": 12000, "javascript": 3230},
    "embedding_model": "voyage_3_5"
  },
  "pipeline": {
    "last_run_id": "run_xyz",
    "last_run_at": "2026-05-10T14:30:00Z",
    "total_indexing_runs": 12,
    "total_embeddings_computed": 45000,
    "total_embeddings_cached": 38000,
    "cache_hit_rate": 0.844
  },
  "eval": {
    "last_eval_run_id": "eval_abc",
    "last_eval_at": "2026-05-10T15:00:00Z",
    "last_mrr": 0.72,
    "last_ndcg_at_10": 0.68,
    "total_eval_runs": 5
  }
}
```

**Data sources:** Aggregated from the PostgreSQL metadata tables (`repos`, `indexing_runs`, `eval_runs`) and a count query against Azure AI Search.

### 2.6 Eval API

#### `POST /api/eval/run` — Trigger Evaluation

Triggers the eval harness against the current (or specified) pipeline configuration.

**Request:**

```json
{
  "config_path": "./configs/experiment-01.yaml",
  "compare_to": "eval_run_abc123",
  "dataset_path": "./eval/dataset.json"
}
```

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `config_path` | string | no | active config | Path to pipeline config YAML |
| `compare_to` | string | no | null | Previous run_id for delta comparison |
| `dataset_path` | string | no | from config | Path to eval dataset JSON |

**Response:**

```json
{
  "run_id": "eval_run_xyz",
  "status": "running",
  "started_at": "2026-05-12T10:00:00Z"
}
```

**Note:** For the MVP, eval runs are **synchronous** — the API blocks until the eval completes. This is acceptable because the eval harness runs a fixed dataset of 100–200 queries, which takes seconds to minutes, not hours. If this becomes a problem, we add a background worker post-MVP.

#### `GET /api/eval/results/{run_id}` — Eval Results

**Response:**

```json
{
  "run_id": "eval_run_xyz",
  "status": "completed",
  "config_snapshot": { "...": "..." },
  "dataset_version": "v1.2",
  "metrics": {
    "mrr": 0.72,
    "ndcg_at_5": 0.65,
    "ndcg_at_10": 0.68,
    "recall_at_10": 0.45,
    "recall_at_100": 0.89,
    "precision_at_10": 0.62,
    "latency_p50_ms": 280,
    "latency_p95_ms": 520,
    "latency_p99_ms": 890
  },
  "per_query_type": {
    "conceptual": {"mrr": 0.68, "ndcg_at_10": 0.64},
    "navigational": {"mrr": 0.85, "ndcg_at_10": 0.80},
    "dependency": {"mrr": 0.60, "ndcg_at_10": 0.55}
  },
  "comparison": {
    "baseline_run_id": "eval_run_abc123",
    "mrr_delta": 0.05,
    "ndcg_at_10_delta": 0.03
  },
  "created_at": "2026-05-12T10:05:00Z"
}
```

### 2.7 Feedback API — `POST /api/feedback`

Collects relevance judgments from the query UI. These feed back into the eval dataset per PRD Section 5.9.

**Request:**

```json
{
  "query_id": "q_abc123",
  "chunk_id": "a1b2c3",
  "relevance": 3,
  "judged_by": "drew"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `query_id` | string | yes | The query this judgment applies to |
| `chunk_id` | string | yes | The result chunk being judged |
| `relevance` | integer | yes | 0=irrelevant, 1=marginal, 2=relevant, 3=highly relevant |
| `judged_by` | string | yes | Free-text identifier (no auth, so this is honor-system) |

**Response:** `201 Created` with the judgment ID.

**Storage:** Written to the `eval_judgments` table. A separate utility (or CLI command) exports judgments to the eval dataset JSON format for Kane's harness.

### 2.8 Query History — `GET /api/query-history`

Returns recent queries for the query UI's history feature.

**Query params:**

| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `limit` | integer | 50 | Number of queries to return (1–200) |
| `offset` | integer | 0 | Pagination offset |

**Response:**

```json
{
  "queries": [
    {
      "query_id": "q_abc123",
      "query": "function that validates email addresses",
      "filters": {"repo_id": "flask", "language": "python"},
      "strategy": {"retriever": "hybrid_rrf", "ranker": "cross_encoder"},
      "result_count": 10,
      "total_latency_ms": 350,
      "created_at": "2026-05-12T09:30:00Z"
    }
  ],
  "total": 142
}
```

### 2.9 Config Validation — `GET /api/config/validate`

Validates the active pipeline configuration. Same logic as `codesearch config validate` CLI.

**Response:**

```json
{
  "valid": true,
  "config_name": "experiment-voyage35-treesitter-hybrid",
  "checks": [
    {"check": "yaml_syntax", "status": "pass"},
    {"check": "strategy_ids_valid", "status": "pass"},
    {"check": "azure_search_reachable", "status": "pass"},
    {"check": "embedding_api_reachable", "status": "pass"},
    {"check": "postgresql_reachable", "status": "pass"},
    {"check": "repos_defined", "status": "pass"}
  ],
  "errors": [],
  "warnings": ["Embedding model 'voyage_3_5' requires VOYAGE_API_KEY env var to be set"]
}
```

### 2.10 Health & Readiness

#### `GET /health` — Liveness

Returns `200 OK` if the server process is running. No dependency checks. Used by infrastructure probes.

```json
{"status": "ok"}
```

#### `GET /ready` — Readiness

Checks that critical dependencies are reachable. Returns `200` if all pass, `503` if any fail.

```json
{
  "status": "ready",
  "checks": {
    "postgresql": "ok",
    "azure_search": "ok",
    "embedding_api": "ok"
  }
}
```

---

## 3. CLI Backend

The PRD is CLI-first. The web API exists to serve the query interface — all pipeline operations are driven by CLI commands.

### 3.1 CLI Framework

**Click** (per architecture doc). The CLI entry point is `codesearch`, with subcommands mapping 1:1 to PRD Section 8.

```
codesearch
├── sync            # clone/update repos
├── index           # run ingestion pipeline
├── eval            # run evaluation harness
├── query           # execute a search query
├── serve           # start the web server
├── stats           # show index statistics
├── config
│   └── validate    # validate pipeline config
└── cache
    └── clear       # clear embedding/summary caches
```

### 3.2 Command Specifications

#### `codesearch sync`

Invokes Parker's `RepoSyncer` to clone or update repos.

```
Options:
  --config PATH     Pipeline config file (default: codesearch.yaml)
  --repo LABEL      Sync a single repo by label
  --full            Force full re-clone (ignore incremental)
```

**Implementation:** Loads config, instantiates `RepoSyncer`, calls `syncer.sync()` for each repo (or a specific one), updates `repos` table with new `last_indexed_sha`.

#### `codesearch index`

Runs the full ingestion pipeline: chunk → summarize → embed → write index.

```
Options:
  --config PATH          Pipeline config file
  --repo LABEL           Index a single repo
  --incremental          Process only changed files (default: true)
  --no-incremental       Force full reindex
  --skip-summarize       Skip summarization step
```

**Implementation:** Calls Parker's `run_pipeline()` orchestrator. Records the run in `indexing_runs` table. Prints progress and summary statistics to stdout.

#### `codesearch eval`

Runs Kane's evaluation harness.

```
Options:
  --config PATH          Pipeline config file
  --dataset PATH         Eval dataset file (default: from config)
  --compare RUN_ID       Compare against a previous run
  --output PATH          Write results to file
```

**Implementation:** Calls Kane's `EvalHarness.run()`, stores results in `eval_runs` table, prints metrics to stdout. If `--compare` is given, also prints the delta report.

#### `codesearch query "<text>"`

Executes a single search query from the command line.

```
Arguments:
  QUERY                  Search query text (required)

Options:
  --config PATH          Pipeline config file
  --repo LABEL           Filter by repo
  --language LANG        Filter by language
  --path-prefix PREFIX   Filter by file path prefix
  --retriever STRATEGY   Override retriever strategy
  --ranker STRATEGY      Override ranker strategy
  --top-k N              Number of results (default: 10)
  --format FORMAT        Output format: table, json (default: table)
```

**Implementation:** Constructs a retrieval config from CLI args + config file, calls Kane's `Retriever.retrieve()` → `Ranker.rank()`, formats output. Does NOT go through the web API — calls the pipeline functions directly.

#### `codesearch serve`

Starts the FastAPI web server.

```
Options:
  --config PATH          Pipeline config file
  --host HOST            Bind address (default: 0.0.0.0)
  --port PORT            Port (default: 8000)
  --reload               Enable auto-reload for development
```

**Implementation:** Starts Uvicorn with the FastAPI app. The app is initialized with the pipeline config, which provides access to the retriever, ranker, and database connections.

#### `codesearch stats`

Shows index and pipeline statistics.

```
Options:
  --config PATH          Pipeline config file
  --format FORMAT        Output format: table, json (default: table)
```

**Implementation:** Queries `repos`, `indexing_runs`, `eval_runs` tables, counts documents in Azure AI Search, prints a summary. Same data as `GET /api/stats`.

#### `codesearch config validate`

Validates the pipeline configuration file.

```
Options:
  --config PATH          Pipeline config file (default: codesearch.yaml)
```

**Implementation:** Parses YAML, validates schema against Pydantic model, checks that strategy IDs are registered, optionally pings external services (AI Search, embedding API, PostgreSQL) if `--connectivity` flag is set.

#### `codesearch cache clear`

Clears embedding and/or summary caches in PostgreSQL.

```
Options:
  --config PATH          Pipeline config file
  --embeddings           Clear embedding cache only
  --summaries            Clear summary cache only
  --all                  Clear all caches (default)
```

**Implementation:** `DELETE FROM chunk_cache` and/or `DELETE FROM summary_cache`. Prompts for confirmation before executing.

### 3.3 Configuration Loading

All commands accept `--config PATH` (defaulting to `codesearch.yaml` in the working directory).

Configuration loading steps:

1. Read YAML file, parse with PyYAML.
2. Interpolate environment variables (`${VAR_NAME}` syntax). Raise if a referenced env var is missing and has no default.
3. Validate against the Pydantic config model (`PipelineConfig`). Fail early with clear error messages.
4. Resolve strategy IDs against the registries. Fail if a strategy ID is unknown.

```python
class PipelineConfig(BaseModel):
    pipeline: PipelineMetadata
    repos: list[RepoConfig]
    sync: SyncConfig
    chunker: ChunkerConfig
    summarizer: SummarizerConfig
    embedder: EmbedderConfig
    index: IndexConfig
    retriever: RetrieverConfig
    ranker: RankerConfig
    eval: EvalConfig

def load_config(path: str) -> PipelineConfig:
    """Load and validate pipeline configuration from YAML."""
    with open(path) as f:
        raw = yaml.safe_load(f)
    resolved = interpolate_env_vars(raw)
    return PipelineConfig(**resolved)
```

Environment variable interpolation is the only templating mechanism. No Jinja, no includes, no inheritance. Secrets (API keys) are always referenced via env vars and never appear in config files.

---

## 4. Query Interface Backend

The query interface is a web UI (Ash's React frontend) backed by the FastAPI server. My job is the backend plumbing — serve the static assets, provide the API endpoints, and store the operational data.

### 4.1 Static Asset Serving

The FastAPI server serves the React build output as static files. In development, the React dev server proxies API requests to FastAPI.

```python
# Production: serve React build
app.mount("/", StaticFiles(directory="frontend/build", html=True))

# API routes mounted at /api/* take precedence
app.include_router(api_router, prefix="/api")
```

This means `codesearch serve` is a single process that serves both the API and the UI. No nginx, no separate frontend server for the MVP.

### 4.2 Query Flow (UI → Backend)

```
Browser
  │
  ├── User types query, selects filters + strategy
  │
  ▼
POST /api/query  ──────────────────────────────────┐
  │                                                 │
  ▼                                                 │
FastAPI handler                                     │
  │                                                 │
  ├── Validate request (Pydantic)                   │
  ├── Generate query_id (UUID)                      │
  ├── Build retrieval config from request + defaults │
  ├── Call retriever.retrieve(query, config)     ◄── Kane's module
  ├── Call ranker.rank(query, candidates, config) ◄── Kane's module
  ├── Assemble response with scores + latency       │
  ├── Store query + results in query_history table   │
  └── Return QueryResponse                          │
                                                    │
  ▼                                                 │
Browser renders results                             │
  │                                                 │
  ├── User clicks thumbs up/down on a result        │
  ▼                                                 │
POST /api/feedback  ───────────────────────────────┘
  │
  ▼
Write to eval_judgments table
```

### 4.3 Relevance Feedback Collection

When a user judges a result (thumbs up/down or "highly relevant" flag), the UI sends a `POST /api/feedback` request. The backend:

1. Validates that the `query_id` exists in `query_history`.
2. Validates that the `chunk_id` was in the result set for that query.
3. Writes the judgment to `eval_judgments` with the query text (looked up from `query_history`).
4. Returns `201 Created`.

**Export to eval dataset:** A CLI utility (or part of `codesearch eval`) reads `eval_judgments` and exports them in the eval dataset JSON format (PRD Section 5.8). This bridges the gap between human feedback in the UI and automated eval runs.

```python
# Future CLI command or utility function
def export_judgments_to_eval_dataset(db, output_path: str):
    """Export relevance judgments to eval dataset format."""
    judgments = db.execute("SELECT * FROM eval_judgments ORDER BY created_at")
    # Group by query, format per PRD Section 5.8 schema
    # Merge with existing dataset (avoid duplicates)
    ...
```

### 4.4 Query History Storage

Every query executed through the API is stored in the `query_history` table (see Section 5). This enables:

- The "recent queries" list in the UI
- Reloading previous results without re-executing the search
- Debugging retrieval quality by replaying queries

---

## 5. Metadata Database Schema

PostgreSQL schema, extending what Ripley defined in the architecture doc. I own the `query_history` table and the migration process; the other tables are shared with the pipeline.

### 5.1 Full Schema

```sql
-- Extension for UUID generation
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Extension for vector storage (embedding cache only)
CREATE EXTENSION IF NOT EXISTS "vector";

-- ============================================================
-- Table: repos
-- Owner: shared (Parker writes, Lambert reads for stats)
-- ============================================================
CREATE TABLE repos (
    repo_id         TEXT PRIMARY KEY,
    url             TEXT NOT NULL,
    branch          TEXT NOT NULL DEFAULT 'main',
    label           TEXT,
    last_indexed_sha TEXT,
    last_indexed_at TIMESTAMPTZ,
    status          TEXT NOT NULL DEFAULT 'new'
        CHECK (status IN ('new', 'syncing', 'indexed', 'error')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================
-- Table: indexing_runs
-- Owner: Parker (pipeline writes run records)
-- ============================================================
CREATE TABLE indexing_runs (
    run_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    repo_id             TEXT NOT NULL REFERENCES repos(repo_id),
    started_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at        TIMESTAMPTZ,
    status              TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'completed', 'failed')),
    files_processed     INT DEFAULT 0,
    files_skipped       INT DEFAULT 0,
    files_errored       INT DEFAULT 0,
    chunks_created      INT DEFAULT 0,
    summaries_generated INT DEFAULT 0,
    summaries_cached    INT DEFAULT 0,
    embeddings_computed INT DEFAULT 0,
    embeddings_cached   INT DEFAULT 0,
    cost_estimate       DECIMAL(10,4) DEFAULT 0,
    error_message       TEXT,
    config_snapshot     JSONB NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_indexing_runs_repo ON indexing_runs(repo_id);
CREATE INDEX idx_indexing_runs_started ON indexing_runs(started_at DESC);

-- ============================================================
-- Table: chunk_cache
-- Owner: Parker (embedder checks/writes cache)
-- ============================================================
CREATE TABLE chunk_cache (
    content_hash    TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    embedding_vector vector,  -- pgvector type, dimensions vary by model
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (content_hash, embedding_model)
);

-- ============================================================
-- Table: summary_cache
-- Owner: Parker (summarizer checks/writes cache)
-- ============================================================
CREATE TABLE summary_cache (
    content_hash    TEXT NOT NULL,
    prompt_version  TEXT NOT NULL,
    summary_text    TEXT NOT NULL,
    model_id        TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (content_hash, prompt_version)
);

-- ============================================================
-- Table: eval_runs
-- Owner: Kane (eval harness writes results)
-- ============================================================
CREATE TABLE eval_runs (
    run_id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    config_snapshot JSONB NOT NULL,
    dataset_version TEXT NOT NULL,
    dataset_path    TEXT,
    metrics_json    JSONB NOT NULL,
    per_query_json  JSONB,
    comparison_run_id UUID REFERENCES eval_runs(run_id),
    comparison_json JSONB,
    status          TEXT NOT NULL DEFAULT 'completed'
        CHECK (status IN ('running', 'completed', 'failed')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_eval_runs_created ON eval_runs(created_at DESC);

-- ============================================================
-- Table: eval_judgments
-- Owner: Lambert (feedback API writes judgments)
-- ============================================================
CREATE TABLE eval_judgments (
    judgment_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_id        UUID NOT NULL REFERENCES query_history(query_id),
    query_text      TEXT NOT NULL,
    chunk_id        TEXT NOT NULL,
    relevance_score INT NOT NULL CHECK (relevance_score BETWEEN 0 AND 3),
    judged_by       TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_eval_judgments_query ON eval_judgments(query_id);
CREATE INDEX idx_eval_judgments_chunk ON eval_judgments(chunk_id);

-- ============================================================
-- Table: query_history
-- Owner: Lambert (query API writes history)
-- ============================================================
CREATE TABLE query_history (
    query_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_text      TEXT NOT NULL,
    filters_json    JSONB,
    strategy_json   JSONB,
    top_k           INT NOT NULL,
    result_count    INT NOT NULL,
    results_json    JSONB NOT NULL,
    latency_ms      INT NOT NULL,
    latency_breakdown_json JSONB,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_query_history_created ON query_history(created_at DESC);
```

**Note on table creation order:** `query_history` must be created before `eval_judgments` because of the foreign key. The migration handles this.

### 5.2 Migration Strategy

Migrations use raw SQL files, executed in order. No ORM migration framework for the MVP — the schema is small and stable enough that numbered SQL files are simpler than Alembic overhead.

```
migrations/
  001_initial_schema.sql      # All tables above
  002_add_query_history.sql   # If we split it out later
```

Migration runner:

```python
def run_migrations(db_url: str, migrations_dir: str = "migrations/"):
    """Apply pending migrations in order."""
    conn = psycopg.connect(db_url)
    # Create migrations tracking table if not exists
    conn.execute("""
        CREATE TABLE IF NOT EXISTS _migrations (
            filename TEXT PRIMARY KEY,
            applied_at TIMESTAMPTZ DEFAULT now()
        )
    """)
    applied = {r[0] for r in conn.execute("SELECT filename FROM _migrations")}
    for sql_file in sorted(Path(migrations_dir).glob("*.sql")):
        if sql_file.name not in applied:
            conn.execute(sql_file.read_text())
            conn.execute("INSERT INTO _migrations (filename) VALUES (%s)", [sql_file.name])
            conn.commit()
```

This is intentionally minimal. If the schema gets complex enough to need Alembic, we add it then. For 7 tables, numbered SQL files work fine.

### 5.3 Database Connection Management

A single connection pool shared across the FastAPI app, created at startup:

```python
from psycopg_pool import ConnectionPool

pool: ConnectionPool | None = None

def init_db(db_url: str):
    global pool
    pool = ConnectionPool(db_url, min_size=2, max_size=10)

def get_db():
    """FastAPI dependency that yields a database connection."""
    with pool.connection() as conn:
        yield conn
```

The CLI commands create a single connection (no pool needed for sequential operations).

---

## 6. Repo Onboarding Flow (MVP)

No webhooks. No GitHub App registration. No API-driven repo management. Repos are added via the YAML config file and indexed via CLI.

### 6.1 Onboarding Steps

1. **Add repo to config YAML:**
   ```yaml
   repos:
     - url: "https://github.com/pallets/flask"
       branch: "main"
       label: "medium-python"
   ```

2. **Run `codesearch sync`:**
   - Clones the repo (first run) or pulls updates (subsequent runs).
   - Creates a row in the `repos` table with status `new` or updates `last_indexed_sha`.

3. **Run `codesearch index --repo medium-python`:**
   - Runs the full pipeline for that repo.
   - Updates `repos.status` to `indexed` and records the run in `indexing_runs`.

4. **Verify with `codesearch stats`:**
   - Shows the repo as indexed with chunk/embedding counts.

### 6.2 Progress Tracking

During indexing, the CLI prints progress to stdout:

```
Indexing repo: medium-python (https://github.com/pallets/flask)
  Syncing... 142 files changed
  Chunking... 1,240 chunks created
  Summarizing... 1,240/1,240 [████████████████████] 100% (892 cached, 348 generated)
  Embedding... 1,240/1,240 [████████████████████] 100% (780 cached, 460 computed)
  Writing index... 1,240 documents upserted
  Done in 4m 32s. Cost estimate: $0.12
```

The `indexing_runs` table stores the final summary. There's no real-time progress API for the MVP — the CLI output is sufficient for a single operator.

### 6.3 Repo Removal

To remove a repo:

1. Remove it from the YAML config.
2. Run `codesearch index` — the pipeline won't process it.
3. Manually clean up: delete chunks from Azure AI Search where `repo_id` matches, delete rows from `repos` and `indexing_runs`.

A `codesearch repo remove <label>` command could automate this. Not MVP-critical, but low-effort to add.

---

## 7. Error Handling

### 7.1 API Error Responses

All API errors follow a consistent format:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Query text must be between 1 and 500 characters",
    "details": {}
  }
}
```

Error codes:

| Code | HTTP Status | Meaning |
|------|-------------|---------|
| `VALIDATION_ERROR` | 400 | Request validation failed |
| `NOT_FOUND` | 404 | Resource not found (query_id, run_id) |
| `SEARCH_UNAVAILABLE` | 503 | Azure AI Search is unreachable |
| `DATABASE_ERROR` | 500 | PostgreSQL error |
| `PIPELINE_ERROR` | 500 | Retrieval or ranking pipeline failed |

### 7.2 CLI Error Handling

CLI commands print errors to stderr and exit with non-zero codes. Config validation errors are printed before any work begins (fail fast). Pipeline errors during indexing log the error for the affected file and continue with the next file (fail forward).

---

## 8. Post-MVP: Auth, Permissions, Multi-Tenancy

Brief notes on what the production path looks like. None of this is built for the MVP.

### 8.1 Authentication

- **Azure AD / Entra ID** integration for user authentication.
- API keys for service-to-service calls.
- JWT bearer tokens on all API endpoints.
- `Authorization: Bearer <token>` header required.

### 8.2 Tenant Isolation

- `tenant_id` field added to all search index documents and database tables.
- API middleware extracts `tenant_id` from the JWT and injects it into all queries.
- Azure AI Search filters include `tenant_id eq '<value>'` on every request.
- Separate database schemas or row-level security per tenant.

### 8.3 Permission Filtering (ACL)

This is the security-critical piece:

- **Permission sync:** A background worker syncs repository permissions from GitHub/GitLab into a Redis ACL cache. Maps `(user_id, repo_id) → allowed`.
- **Pre-retrieval filtering:** Every search query includes a filter clause that restricts results to repos the user has access to. This filter is injected server-side — the client cannot bypass it.
- **Cache invalidation:** Webhook-driven updates when permissions change. TTL-based fallback for missed webhooks.
- **Principle:** The ACL filter is a security boundary, applied at the query layer before results leave the server. It is not a nice-to-have.

### 8.4 Rate Limiting

- Per-user rate limits (requests/minute) using Redis token bucket.
- Per-tenant aggregate limits.
- `429 Too Many Requests` with `Retry-After` header.

### 8.5 Webhook-Based Repo Onboarding

- GitHub App / OAuth App registration for webhook delivery.
- `POST /api/repos` endpoint to register a repo.
- Webhook listener for push events → triggers incremental indexing.
- Azure Event Grid + Service Bus for reliable webhook processing.
- Progress tracking via `GET /api/repos/{repo_id}/status` with real-time updates.

---

## 9. Dependencies on Other Team Members

### From Kane (Search / Retrieval Engineer)

- **Retrieval API contract:** I call `Retriever.retrieve()` and `Ranker.rank()`. I need the exact function signatures, input types, and return types. Kane's search-retrieval doc defines the `SearchResult` dataclass — I'll use that.
- **Filter support:** I pass filter parameters from the API to Kane's retriever. I need to know what filters Kane's retriever accepts and how they map to Azure AI Search OData expressions.
- **Strategy registry:** I need the list of valid `retriever` and `ranker` strategy IDs for API validation and the UI dropdown.
- **Eval harness interface:** I call `EvalHarness.run()` from the eval API and CLI. I need the function signature and return type.

### From Parker (Data / ML Pipeline Engineer)

- **Pipeline orchestrator interface:** The CLI commands `sync`, `index`, and `cache clear` call Parker's pipeline functions. I need `run_pipeline()`, `RepoSyncer`, and cache management functions as callable Python modules.
- **Progress reporting:** For CLI output during indexing, I need Parker's pipeline to emit progress events (callbacks or generator yields) that I can format for the terminal.

### From Brett (Infra / Platform Engineer)

- **PostgreSQL instance:** I need the connection string and the pgvector extension installed. Brett's Bicep template provisions this.
- **Hosting for `codesearch serve`:** For the MVP, this is a local dev machine or a single VM. Brett provisions compute if we need an Azure VM.
- **DNS / networking:** If the web UI needs to be accessible beyond localhost, Brett handles the networking.

### From Ash (Designer)

- **React frontend build output:** I serve this as static files from FastAPI. Ash delivers a build directory that I mount.
- **API contract agreement:** Ash consumes the API endpoints defined above. We align on request/response shapes early.

---

## 10. Dual Storage Backend (Updated 2026-05-13)

The API supports two index backends behind the same interface: **Azure AI Search** (existing) and **local SQLite with sqlite-vec** (new). This enables completely local experimentation with no Azure dependencies.

### 10.1 Backend Selection

Backend selection is config-based with runtime override:

1. **Config file (default):** The `index.backend` field in `codesearch.yaml` sets the default backend.
   ```yaml
   index:
     backend: sqlite_vec          # or "azure_ai_search"
     sqlite:
       db_path: ./data/codesearch.db
     azure_search:
       service_name: ${AZURE_SEARCH_SERVICE}
       index_name: ${AZURE_SEARCH_INDEX}
       api_key_env: AZURE_SEARCH_ADMIN_KEY
   ```

2. **Per-request override:** The `strategy.backend` field on `POST /api/query` overrides the default for that request. This lets the UI switch backends without restarting the server.

3. **Auto-detection:** When `index.backend` is set to `auto`, the server probes available backends at startup:
   - If Azure AI Search credentials are present and the service is reachable → `azure_ai_search`
   - Otherwise → `sqlite_vec` (always available, no external dependencies)
   - The auto-detected backend is logged at startup and returned by `GET /api/config/backends`.

### 10.2 Backend Abstraction

Both backends implement a shared `IndexBackend` protocol:

```python
class IndexBackend(Protocol):
    backend_id: str  # "azure_ai_search" or "sqlite_vec"

    def search(self, query: str, query_vector: list[float],
               filters: dict, top_k: int, mode: str) -> list[ScoredChunk]: ...
    def upsert(self, chunks: list[IndexDocument]) -> int: ...
    def delete(self, repo_id: str, file_path: str) -> int: ...
    def count(self) -> int: ...
    def health_check(self) -> bool: ...
```

Kane's retriever calls `backend.search()` regardless of which implementation is active. The `mode` parameter supports `bm25`, `vector`, or `hybrid` — both backends must implement all three modes.

### 10.3 Backend Configuration Endpoint — `GET /api/config/backends`

Returns available backends and their connection status.

**Response:**

```json
{
  "active_backend": "sqlite_vec",
  "auto_detected": true,
  "backends": [
    {
      "id": "azure_ai_search",
      "name": "Azure AI Search",
      "available": false,
      "status": "not_configured",
      "details": "AZURE_SEARCH_SERVICE env var not set",
      "capabilities": ["bm25", "vector", "hybrid_rrf", "semantic_ranker"]
    },
    {
      "id": "sqlite_vec",
      "name": "SQLite + sqlite-vec",
      "available": true,
      "status": "connected",
      "details": "Database: ./data/codesearch.db (142 MB, 15230 chunks)",
      "capabilities": ["bm25", "vector", "hybrid_rrf"]
    }
  ]
}
```

### 10.4 SQLite Database Schema

When running locally, a single SQLite database file replaces both Azure AI Search (for search) and PostgreSQL (for metadata). The schema mirrors the PostgreSQL tables defined in Section 5 plus a chunks table that replaces the Azure AI Search index.

```sql
-- ============================================================
-- Search Index Tables (replaces Azure AI Search)
-- ============================================================

CREATE TABLE chunks (
    id                TEXT PRIMARY KEY,   -- chunk_id
    repo_id           TEXT NOT NULL,
    file_path         TEXT NOT NULL,
    language          TEXT NOT NULL,
    content           TEXT NOT NULL,
    summary           TEXT,
    start_line        INTEGER NOT NULL,
    end_line          INTEGER NOT NULL,
    token_count       INTEGER NOT NULL,
    parent_scope      TEXT,
    node_type         TEXT,
    imports           TEXT,               -- JSON array, stored as text
    content_hash      TEXT NOT NULL,
    commit_sha        TEXT NOT NULL,
    embedding_model   TEXT NOT NULL,
    indexed_at        TEXT NOT NULL       -- ISO 8601
);

CREATE INDEX idx_chunks_repo ON chunks(repo_id);
CREATE INDEX idx_chunks_language ON chunks(language);
CREATE INDEX idx_chunks_file_path ON chunks(file_path);
CREATE INDEX idx_chunks_content_hash ON chunks(content_hash);

-- FTS5 virtual table for BM25 full-text search
CREATE VIRTUAL TABLE chunks_fts USING fts5(
    id UNINDEXED,
    content,
    summary,
    file_path,
    content='chunks',
    content_rowid='rowid'
);

-- Triggers to keep FTS in sync
CREATE TRIGGER chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, id, content, summary, file_path)
    VALUES (new.rowid, new.id, new.content, new.summary, new.file_path);
END;

CREATE TRIGGER chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, id, content, summary, file_path)
    VALUES ('delete', old.rowid, old.id, old.content, old.summary, old.file_path);
END;

CREATE TRIGGER chunks_au AFTER UPDATE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, id, content, summary, file_path)
    VALUES ('delete', old.rowid, old.id, old.content, old.summary, old.file_path);
    INSERT INTO chunks_fts(rowid, id, content, summary, file_path)
    VALUES (new.rowid, new.id, new.content, new.summary, new.file_path);
END;

-- sqlite-vec virtual table for vector search
-- One table per vector type (content vs summary)
CREATE VIRTUAL TABLE chunks_content_vec USING vec0(
    chunk_id TEXT PRIMARY KEY,
    embedding FLOAT[1024]           -- dimensions configured per model
);

CREATE VIRTUAL TABLE chunks_summary_vec USING vec0(
    chunk_id TEXT PRIMARY KEY,
    embedding FLOAT[1024]
);

-- ============================================================
-- Metadata Tables (replaces PostgreSQL)
-- ============================================================

CREATE TABLE repos (
    repo_id           TEXT PRIMARY KEY,
    url               TEXT NOT NULL,
    branch            TEXT NOT NULL DEFAULT 'main',
    label             TEXT,
    last_indexed_sha  TEXT,
    last_indexed_at   TEXT,
    status            TEXT NOT NULL DEFAULT 'new',
    created_at        TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE indexing_runs (
    run_id             TEXT PRIMARY KEY,
    repo_id            TEXT NOT NULL REFERENCES repos(repo_id),
    started_at         TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at       TEXT,
    status             TEXT NOT NULL DEFAULT 'running',
    files_processed    INTEGER DEFAULT 0,
    files_skipped      INTEGER DEFAULT 0,
    files_errored      INTEGER DEFAULT 0,
    chunks_created     INTEGER DEFAULT 0,
    summaries_generated INTEGER DEFAULT 0,
    summaries_cached   INTEGER DEFAULT 0,
    embeddings_computed INTEGER DEFAULT 0,
    embeddings_cached  INTEGER DEFAULT 0,
    cost_estimate      REAL DEFAULT 0,
    error_message      TEXT,
    config_snapshot    TEXT NOT NULL,         -- JSON
    created_at         TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE chunk_cache (
    content_hash     TEXT NOT NULL,
    embedding_model  TEXT NOT NULL,
    embedding_vector BLOB,                   -- raw float bytes
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (content_hash, embedding_model)
);

CREATE TABLE summary_cache (
    content_hash     TEXT NOT NULL,
    prompt_version   TEXT NOT NULL,
    summary_text     TEXT NOT NULL,
    model_id         TEXT NOT NULL,
    created_at       TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (content_hash, prompt_version)
);

CREATE TABLE eval_runs (
    run_id           TEXT PRIMARY KEY,
    config_snapshot  TEXT NOT NULL,           -- JSON
    dataset_version  TEXT NOT NULL,
    dataset_path     TEXT,
    metrics_json     TEXT NOT NULL,           -- JSON
    per_query_json   TEXT,                    -- JSON
    comparison_run_id TEXT,
    comparison_json  TEXT,                    -- JSON
    status           TEXT NOT NULL DEFAULT 'completed',
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE query_history (
    query_id          TEXT PRIMARY KEY,
    query_text        TEXT NOT NULL,
    filters_json      TEXT,                  -- JSON
    strategy_json     TEXT,                  -- JSON
    top_k             INTEGER NOT NULL,
    result_count      INTEGER NOT NULL,
    results_json      TEXT NOT NULL,          -- JSON
    latency_ms        INTEGER NOT NULL,
    latency_breakdown_json TEXT,              -- JSON
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE eval_judgments (
    judgment_id       TEXT PRIMARY KEY,
    query_id          TEXT NOT NULL REFERENCES query_history(query_id),
    query_text        TEXT NOT NULL,
    chunk_id          TEXT NOT NULL,
    relevance_score   INTEGER NOT NULL CHECK (relevance_score BETWEEN 0 AND 3),
    judged_by         TEXT NOT NULL,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Pipeline run tracking (for pipeline control API)
CREATE TABLE pipeline_runs (
    run_id            TEXT PRIMARY KEY,
    status            TEXT NOT NULL DEFAULT 'pending',
    config_json       TEXT NOT NULL,         -- JSON
    started_at        TEXT,
    completed_at      TEXT,
    progress_json     TEXT,                  -- JSON: per-stage progress
    error_message     TEXT,
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
```

**Key design notes:**

- **Single file:** All data lives in one `codesearch.db` file. Portable — copy the file to share an experiment.
- **FTS5 for BM25:** SQLite's FTS5 extension provides BM25 ranking out of the box. Not as feature-rich as Azure AI Search's analyzer pipeline, but sufficient for experimentation.
- **sqlite-vec for vectors:** The `vec0` virtual table handles HNSW-based approximate nearest neighbor search. Dimensions are configured per embedding model.
- **Hybrid search:** Implemented in Python — run BM25 via FTS5, run vector search via sqlite-vec, merge results with RRF in application code. This mirrors what Azure AI Search does natively, just with manual composition.
- **No pgvector dependency:** The `chunk_cache` table stores embeddings as raw `BLOB` (packed float arrays) instead of using the pgvector extension.
- **JSON columns:** SQLite lacks native JSONB. Config snapshots and results are stored as JSON text. Queried via `json_extract()` where needed.

---

## 11. Pipeline Control API (Updated 2026-05-13)

New endpoints for the pipeline visualization UI, enabling users to trigger, monitor, and inspect pipeline runs from the web interface.

### 11.1 Trigger Pipeline Run — `POST /api/pipeline/run`

Starts a new pipeline run with the specified configuration. Runs asynchronously — returns immediately with a `run_id` for tracking.

**Request:**

```json
{
  "repos": ["flask", "django"],
  "config_overrides": {
    "chunker": {"strategy": "tree_sitter_function"},
    "summarizer": {"strategy": "llm_summary"},
    "embedder": {"model_id": "voyage_3_5"},
    "index": {"backend": "sqlite_vec"}
  },
  "incremental": true
}
```

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `repos` | string[] | no | all repos | Repo labels to process |
| `config_overrides` | object | no | {} | Per-stage strategy overrides on top of active config |
| `incremental` | boolean | no | true | Whether to process only changed files |

**Response:**

```json
{
  "run_id": "run_20260513_abc123",
  "status": "pending",
  "created_at": "2026-05-13T10:00:00Z"
}
```

**Implementation notes:**

- The pipeline run executes in a background thread (not a separate process). For the MVP, only one pipeline run at a time — concurrent requests return `409 Conflict`.
- The run calls Parker's `run_pipeline()` with a progress callback that updates the `pipeline_runs` table and pushes SSE events.
- Config overrides are merged on top of the active `codesearch.yaml` config. The merged config snapshot is stored in `pipeline_runs.config_json`.

### 11.2 Pipeline Run Status — `GET /api/pipeline/status`

Returns the status and progress of the current (or most recent) pipeline run.

**Query params:**

| Param | Type | Default | Description |
|-------|------|---------|-------------|
| `run_id` | string | latest | Specific run to query |

**Response:**

```json
{
  "run_id": "run_20260513_abc123",
  "status": "running",
  "started_at": "2026-05-13T10:00:01Z",
  "progress": {
    "current_stage": "embedding",
    "stages": [
      {
        "stage": "sync",
        "status": "completed",
        "started_at": "2026-05-13T10:00:01Z",
        "completed_at": "2026-05-13T10:00:15Z",
        "details": {"files_changed": 142}
      },
      {
        "stage": "chunking",
        "status": "completed",
        "started_at": "2026-05-13T10:00:15Z",
        "completed_at": "2026-05-13T10:01:20Z",
        "details": {"chunks_created": 1240}
      },
      {
        "stage": "summarization",
        "status": "completed",
        "started_at": "2026-05-13T10:01:20Z",
        "completed_at": "2026-05-13T10:03:45Z",
        "details": {"generated": 348, "cached": 892}
      },
      {
        "stage": "embedding",
        "status": "running",
        "started_at": "2026-05-13T10:03:45Z",
        "details": {"computed": 230, "cached": 450, "total": 1240, "percent": 55}
      },
      {
        "stage": "indexing",
        "status": "pending"
      }
    ]
  },
  "config_snapshot": { "...": "..." }
}
```

### 11.3 Available Strategies — `GET /api/pipeline/stages`

Returns the list of available strategies for each pipeline stage. Used by the pipeline visualization UI to populate dropdowns.

**Response:**

```json
{
  "stages": [
    {
      "stage": "chunker",
      "strategies": [
        {"id": "fixed_size", "name": "Fixed Size", "description": "Split every N tokens with overlap"},
        {"id": "tree_sitter_function", "name": "Tree-sitter (Function)", "description": "AST-aware, one chunk per function/method"},
        {"id": "tree_sitter_class", "name": "Tree-sitter (Class)", "description": "AST-aware, one chunk per class"},
        {"id": "file_level", "name": "File Level", "description": "Entire file as one chunk"},
        {"id": "hybrid", "name": "Hybrid", "description": "Tree-sitter for supported languages, fixed_size fallback"}
      ]
    },
    {
      "stage": "summarizer",
      "strategies": [
        {"id": "none", "name": "None", "description": "Skip summarization"},
        {"id": "llm_summary", "name": "LLM Summary", "description": "LLM-generated functional description"},
        {"id": "llm_summary_with_context", "name": "LLM Summary + Context", "description": "LLM summary with file/scope context"},
        {"id": "docstring_extract", "name": "Docstring Extract", "description": "Extract existing docstrings, fallback to LLM"}
      ]
    },
    {
      "stage": "embedder",
      "strategies": [
        {"id": "openai_v3_large", "name": "OpenAI v3 Large", "dimensions": 3072},
        {"id": "openai_v3_small", "name": "OpenAI v3 Small", "dimensions": 1536},
        {"id": "voyage_3_5", "name": "Voyage 3.5", "dimensions": 1024},
        {"id": "voyage_code_3", "name": "Voyage Code 3", "dimensions": 1024},
        {"id": "jina_code", "name": "Jina Code 0.5B", "dimensions": 768}
      ]
    },
    {
      "stage": "retriever",
      "strategies": [
        {"id": "bm25_only", "name": "BM25 Only"},
        {"id": "vector_only", "name": "Vector Only"},
        {"id": "hybrid_rrf", "name": "Hybrid RRF"}
      ]
    },
    {
      "stage": "ranker",
      "strategies": [
        {"id": "none", "name": "No Reranking"},
        {"id": "cross_encoder", "name": "Cross-Encoder"}
      ]
    },
    {
      "stage": "index_backend",
      "strategies": [
        {"id": "azure_ai_search", "name": "Azure AI Search"},
        {"id": "sqlite_vec", "name": "SQLite + sqlite-vec"}
      ]
    }
  ]
}
```

### 11.4 Real-Time Pipeline Progress — `GET /api/pipeline/events`

Server-Sent Events (SSE) endpoint for real-time pipeline progress updates. The pipeline visualization UI connects to this endpoint and receives events as each stage starts, progresses, and completes.

**Why SSE over WebSocket:** SSE is simpler — it's unidirectional (server → client), works over standard HTTP, automatically reconnects, and doesn't require a WebSocket upgrade. The pipeline UI only needs to receive updates, not send them. FastAPI supports SSE via `StreamingResponse` with `text/event-stream` content type.

**Event types:**

```
event: stage_started
data: {"run_id": "run_abc", "stage": "chunking", "timestamp": "2026-05-13T10:00:15Z"}

event: stage_progress
data: {"run_id": "run_abc", "stage": "embedding", "computed": 230, "total": 1240, "percent": 18}

event: stage_completed
data: {"run_id": "run_abc", "stage": "chunking", "duration_ms": 65000, "details": {"chunks_created": 1240}}

event: run_completed
data: {"run_id": "run_abc", "status": "completed", "duration_ms": 272000}

event: run_failed
data: {"run_id": "run_abc", "stage": "embedding", "error": "Voyage API rate limit exceeded"}
```

**Implementation:**

```python
from fastapi.responses import StreamingResponse
import asyncio
from collections import defaultdict

# In-memory event bus — sufficient for single-process MVP
_event_queues: dict[str, list[asyncio.Queue]] = defaultdict(list)

async def pipeline_event_generator(run_id: str | None):
    queue = asyncio.Queue()
    key = run_id or "__all__"
    _event_queues[key].append(queue)
    try:
        while True:
            event = await queue.get()
            yield f"event: {event['type']}\ndata: {json.dumps(event['data'])}\n\n"
            if event['type'] in ('run_completed', 'run_failed'):
                break
    finally:
        _event_queues[key].remove(queue)

@app.get("/api/pipeline/events")
async def pipeline_events(run_id: str | None = None):
    return StreamingResponse(
        pipeline_event_generator(run_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )
```

---

## 12. Local Mode (Updated 2026-05-13)

When running locally without Azure, the system operates fully self-contained with no external dependencies beyond the Python environment and optionally an LLM/embedding API endpoint.

### 12.1 What "Local Mode" Means

- **No Azure AI Search** — search index stored in SQLite with sqlite-vec.
- **No PostgreSQL** — all metadata stored in the same SQLite database.
- **No Azure credential requirements** — `codesearch serve` starts without any Azure environment variables.
- **Single command:** `codesearch serve` starts the FastAPI server, initializes the SQLite database (creating it if it doesn't exist), and is ready to accept queries and pipeline runs.

### 12.2 Auto-Detection Logic

At startup, the server detects which backends are available:

```python
def detect_backends(config: PipelineConfig) -> list[str]:
    available = []

    # SQLite is always available
    available.append("sqlite_vec")

    # Azure AI Search: check if credentials and service are configured
    if config.index.azure_search and config.index.azure_search.service_name:
        try:
            client = SearchClient(...)
            client.get_document_count()
            available.append("azure_ai_search")
        except Exception:
            logger.warning("Azure AI Search configured but unreachable")

    return available
```

The active backend is chosen by priority:
1. Explicit `index.backend` setting in config → use that (fail if unavailable).
2. `index.backend: auto` → use Azure AI Search if available, else SQLite.
3. No `index.backend` setting → same as `auto`.

### 12.3 `codesearch serve` in Local Mode

```
$ codesearch serve
Code Search server starting...
  Config: codesearch.yaml
  Backend: sqlite_vec (auto-detected)
  Database: ./data/codesearch.db (new — will be created)
  Azure AI Search: not configured
  PostgreSQL: not configured (using SQLite)
  Embedding API: http://localhost:11434 (Ollama)

Server running at http://localhost:8000
  API docs: http://localhost:8000/docs
  Query UI: http://localhost:8000
```

### 12.4 Configuration for Local Mode

Minimal config example — no Azure references at all:

```yaml
pipeline:
  name: local-experiment
  version: "1.0"

repos:
  - url: "https://github.com/pallets/flask"
    branch: "main"
    label: "flask"

index:
  backend: auto
  sqlite:
    db_path: ./data/codesearch.db

embedder:
  model_id: custom
  api_endpoint: http://localhost:11434/api/embeddings
  dimensions: 768
  batch_size: 32

chunker:
  strategy: tree_sitter_function

summarizer:
  strategy: none

retriever:
  strategy: hybrid_rrf

ranker:
  strategy: none
```

### 12.5 SQLite Connection Management

```python
import sqlite3

_local_db: sqlite3.Connection | None = None

def init_local_db(db_path: str):
    """Initialize the SQLite database for local mode."""
    global _local_db
    _local_db = sqlite3.connect(db_path, check_same_thread=False)
    _local_db.execute("PRAGMA journal_mode=WAL")      # concurrent reads
    _local_db.execute("PRAGMA foreign_keys=ON")
    _local_db.execute("PRAGMA busy_timeout=5000")
    _run_sqlite_migrations(_local_db)

def get_local_db():
    """FastAPI dependency that yields the SQLite connection."""
    yield _local_db
```

**WAL mode** is critical — it allows the FastAPI server to serve read queries while the pipeline writes new chunks. Without WAL, concurrent access would cause `SQLITE_BUSY` errors.

### 12.6 Readiness Check in Local Mode

The `GET /ready` endpoint adapts to the active backend:

```json
{
  "status": "ready",
  "mode": "local",
  "checks": {
    "sqlite": "ok",
    "embedding_api": "ok"
  }
}
```

PostgreSQL and Azure AI Search checks are skipped when running in local mode. The readiness check only validates the backends that are actually in use.

---

## 13. Shared API Contract (Updated 2026-05-13)

The query API (`POST /api/query`) returns the **exact same response shape** regardless of which backend is active. Clients should not need to know or care which backend served the results.

### 13.1 Contract Guarantees

1. **Same request schema.** The `QueryRequest` Pydantic model is the contract. Both backends accept the same filters and strategy overrides.
2. **Same response schema.** The `QueryResponse` Pydantic model is the contract. Both backends return `ChunkResult` objects with the same fields.
3. **Same scoring semantics.** `scores.retrieval_score` is normalized to [0, 1] regardless of backend. BM25 scores from FTS5 and Azure AI Search are both min-max normalized before returning.
4. **Backend transparency.** The response `metadata` includes a `backend` field so the UI can display which backend was used, but the result structure is identical.

### 13.2 Response Metadata Extension

The query response `metadata` object is extended:

```json
{
  "metadata": {
    "total_results": 10,
    "backend": "sqlite_vec",
    "retriever_strategy": "hybrid_rrf",
    "ranker_strategy": "cross_encoder",
    "latency": {
      "embed_ms": 45,
      "retrieve_ms": 120,
      "rerank_ms": 180,
      "total_ms": 350
    }
  }
}
```

### 13.3 Backend-Specific Limitations

While the contract is shared, not all backends have feature parity:

| Feature | Azure AI Search | SQLite + sqlite-vec |
|---------|----------------|---------------------|
| BM25 text search | Native Lucene analyzers | FTS5 (simpler tokenization) |
| Vector search | HNSW (managed, tunable) | sqlite-vec HNSW (in-process) |
| Hybrid RRF | Native server-side | Application-level Python merge |
| Semantic ranker | Built-in option | Not available |
| Faceted filtering | Native pre/post-filter | SQL WHERE clauses |
| Multi-vector fields | Native | Separate virtual tables |
| Scale | 2GB+ (Basic tier) | Practical limit ~500MB–1GB |

These limitations are documented in the `GET /api/config/backends` response capabilities list so the UI can adapt (e.g., hide the semantic ranker option when SQLite is active).

---

## 14. Implementation Timeline (Updated 2026-05-13)

Aligned with Dallas's roadmap:

| Week | Deliverable |
|------|-------------|
| **W1** | This design doc. PostgreSQL schema design. |
| **W2** | PostgreSQL migrations. SQLite schema + migration runner. Tables created. |
| **W3** | CLI scaffolding: `codesearch sync`, `codesearch index` (wrapping Parker's pipeline). |
| **W4** | `POST /api/query` endpoint (wrapping Kane's retriever). Health/readiness endpoints. `GET /api/config/backends`. Backend abstraction layer (`IndexBackend` protocol). |
| **W5** | `codesearch eval`, `codesearch query` CLI commands. SQLite+sqlite-vec backend implementation. |
| **W6** | Query interface backend: full API surface, feedback collection, eval API. `codesearch serve` with local mode. |
| **W7** | Query history, `GET /api/stats`, `codesearch config validate`, side-by-side comparison backend. Pipeline control API (`/api/pipeline/*`). SSE progress stream. |
| **W9** | API hardening: input validation, error handling, timeouts. |
