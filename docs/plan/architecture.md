# Code Search MVP — Architecture Design

**Author:** Ripley (Dev Lead / Architect)
**Date:** 2026-05-12
**Status:** Draft — pending team review
**PRD Reference:** [docs/prd-code-search-mvp.md](../prd-code-search-mvp.md)
**Roadmap Reference:** [docs/plan/roadmap.md](roadmap.md)

---

## 1. Guiding Principles

The PRD is explicit: this is an experimentation platform, not a production system. Every architecture decision follows from that:

1. **Swappability over performance.** Every pipeline stage uses a strategy interface. Swap an implementation, re-run eval, measure the delta.
2. **Measure everything.** If we can't measure the impact of a change, the change is worthless.
3. **Content-hash everything.** Embeddings and summaries are expensive. Never recompute what hasn't changed.
4. **Deploy incrementally.** Brett's Bicep foundation (Step 0) goes down first. Services layer on as we build them.
5. **Simple beats clever.** No microservices, no message queues, no async job frameworks for the MVP. A CLI that calls functions in sequence.
6. **Local-first, cloud-optional.** (Updated 2026-05-13) A developer can clone the repo, run `codesearch serve`, and experiment with the full pipeline — chunking, embedding, indexing, searching — without provisioning any Azure resources. Azure is an upgrade, not a prerequisite.

---

## 2. Tech Stack Decision

### Language: Python

The CLI, pipeline, and eval harness will be written in **Python 3.12+**.

Rationale:
- tree-sitter has first-class Python bindings (`py-tree-sitter`). This is the most critical dependency — our chunking architecture lives or dies on tree-sitter.
- Every embedding API SDK (OpenAI, Voyage, Jina) ships Python-first.
- The data pipeline pattern (read → transform → batch write) maps naturally to Python generators and itertools.
- The eval harness needs numpy/scipy for MRR/NDCG computation. No point fighting the ecosystem.
- Drew and the team can iterate faster in Python for an experiment platform. If this graduates to production, we can rewrite hot paths.

The query interface (web UI) will be a **lightweight Python backend** (FastAPI) serving a **React frontend** (Ash's domain). FastAPI gives us automatic OpenAPI docs, which Lambert can use for the API layer.

See **ADR-001** below for the full decision record.

### Key Dependencies

| Dependency | Purpose | Version Constraint |
|---|---|---|
| `py-tree-sitter` | AST parsing for chunking | ≥0.22 |
| `tree-sitter-languages` | Pre-compiled grammars | Latest |
| `openai` | Azure OpenAI / embedding API calls | ≥1.0 |
| `azure-search-documents` | Azure AI Search SDK | ≥11.4 |
| `psycopg[binary]` | PostgreSQL metadata DB | ≥3.1 |
| `fastapi` + `uvicorn` | Query interface API server | Latest |
| `pyyaml` | Configuration parsing | ≥6.0 |
| `click` | CLI framework | ≥8.0 |
| `tiktoken` | Token counting | Latest |
| `numpy` | Eval metric computation | ≥1.26 |
| `sqlite-vec` | Local vector search in SQLite (Updated 2026-05-13) | Latest |
| `aiosqlite` | Async SQLite access (Updated 2026-05-13) | Latest |
| `react` + `vite` | Frontend SPA (Updated 2026-05-13) | Latest |

---

## 3. System Architecture

### 3.1 High-Level Data Flow (Updated 2026-05-13)

```
CLI / Web UI
 │
 ├── codesearch sync     →  RepoSyncer  →  Changeset (files on disk)
 ├── codesearch index    →  Pipeline orchestrator:
 │     Chunker(strategy) → Summarizer(strategy) → Embedder(strategy)
 │       → IndexWriter(backend)  ──┬── AzureSearchWriter (Azure AI Search)
 │                                 └── SQLiteWriter      (local SQLite + sqlite-vec)
 ├── codesearch eval     →  EvalHarness  →  Retriever(backend) → Ranker(strategy) → Metrics
 ├── codesearch query    →  Retriever(backend) → Ranker(strategy) → formatted output
 └── codesearch serve    →  FastAPI server + React UI (unified local/Azure app)
                              └── Pipeline Visualization UI

  Backend selection:
  ┌─────────────────────────────────────────────────────┐
  │  config.index.backend: "azure_search" | "sqlite"    │
  │                                                     │
  │  "sqlite"       → SQLiteWriter + SQLiteRetriever    │
  │  "azure_search" → AzureSearchWriter + AzureRetriever│
  └─────────────────────────────────────────────────────┘
```

All pipeline stages are **synchronous, single-process** for the MVP. The CLI runs on a dev machine or a single Azure VM. We are not building a distributed system.

The web UI (React + FastAPI) is the **same application** in local and Azure modes. The only difference is configuration: which backends are available and which are selected. See Section 3.8 for the unified application architecture.

### 3.2 Strategy Pattern

Every pipeline stage that the PRD identifies as "swappable" implements a common base protocol:

```python
from typing import Protocol, TypeVar, Any

class PipelineStrategy(Protocol):
    """Base protocol for all swappable pipeline components."""
    strategy_id: str

    def validate_config(self, config: dict) -> None:
        """Raise on invalid configuration."""
        ...
```

Each stage defines its own protocol extending this:

```python
class ChunkerStrategy(Protocol):
    strategy_id: str
    def chunk(self, file_path: str, content: str, language: str, config: dict) -> list[Chunk]: ...

class SummarizerStrategy(Protocol):
    strategy_id: str
    def summarize(self, chunk: Chunk, config: dict) -> Summary: ...

class EmbedderStrategy(Protocol):
    strategy_id: str
    def embed(self, texts: list[str], config: dict) -> list[list[float]]: ...

class RetrieverStrategy(Protocol):
    strategy_id: str
    def retrieve(self, query: str, config: dict) -> list[ScoredChunk]: ...

class RankerStrategy(Protocol):
    strategy_id: str
    def rank(self, query: str, candidates: list[ScoredChunk], config: dict) -> list[ScoredChunk]: ...

# (Added 2026-05-13) Backend-agnostic interfaces for index operations
class IndexWriterStrategy(Protocol):
    backend_id: str
    def write(self, chunks: list[Chunk], summaries: list[Summary], embeddings: list[list[float]], config: dict) -> WriteReport: ...
    def delete(self, repo_id: str, file_path: str, config: dict) -> int: ...

class RetrieverBackend(Protocol):
    backend_id: str
    def retrieve(self, query: str, query_vector: list[float], config: dict) -> list[ScoredChunk]: ...
```

Strategies are registered in a simple dictionary. The configuration YAML names a `strategy_id`; the pipeline looks it up:

```python
CHUNKER_REGISTRY: dict[str, type[ChunkerStrategy]] = {
    "fixed_size": FixedSizeChunker,
    "tree_sitter_function": TreeSitterFunctionChunker,
    "tree_sitter_class": TreeSitterClassChunker,
    "file_level": FileLevelChunker,
    "hybrid": HybridChunker,
}
```

No dependency injection framework. No plugin loading. A dict and a factory function. See **ADR-003**.

### 3.3 Index Backends (Updated 2026-05-13)

The system supports **two index backends** behind common strategy interfaces (`IndexWriter`, `Retriever`, `Ranker`). The backend is selected via `config.index.backend` and can be changed without modifying application code.

#### 3.3.1 Azure AI Search Backend

The PRD designates Azure AI Search as the default for Azure-deployed and remote experiments. We're going with it. The alternative was pgvector, and here's why we're not:

| Criterion | Azure AI Search | pgvector |
|---|---|---|
| **BM25 + vector in one query** | Yes, native hybrid with RRF | No — BM25 via `tsvector` is separate from vector search. Manual RRF implementation required. |
| **Managed HNSW** | Yes, with tunable `m`, `efConstruction`, `efSearch` | Yes, but requires index management and vacuum tuning |
| **Faceted filtering** | Native, pre/post-filter | Requires manual query composition |
| **Multi-vector fields** | Yes (`content_vector` + `summary_vector` as separate fields) | Possible but awkward — one vector column per field |
| **Semantic ranker** | Built-in option | Not available |
| **Operational burden** | Managed PaaS | Must manage PostgreSQL server for vector workload patterns |
| **Cost (MVP scale)** | Free tier: 50MB / 3 indexes. Basic: ~$75/mo | Already paying for PostgreSQL for metadata — marginal cost is lower |
| **Scale ceiling** | Basic tier: 2GB, 1 replica. Sufficient for 5–10 repos. | No hard limit, but performance tuning is on us |

**Decision:** Azure AI Search for cloud-deployed experiments. The native hybrid search is the killer feature — we'd spend weeks reimplementing RRF correctly in PostgreSQL, and that's weeks not spent on retrieval quality. pgvector remains viable for production if cost or control becomes an issue.

See **ADR-002** for the full record.

#### 3.3.2 SQLite Backend (Added 2026-05-13)

For **fully local experiments with zero Azure dependency**, the system provides a SQLite-based index backend:

| Criterion | SQLite + sqlite-vec |
|---|---|
| **BM25 search** | SQLite FTS5 — full-text search on `content` and `summary` fields |
| **Vector search** | `sqlite-vec` extension — HNSW-like ANN search on embedding columns |
| **Hybrid search** | Manual RRF fusion in Python (BM25 scores from FTS5 + vector scores from sqlite-vec) |
| **Multi-vector fields** | Separate virtual tables for `content_vector` and `summary_vector` |
| **Filtering** | Standard SQL WHERE clauses on metadata columns |
| **Operational burden** | Zero — single file on disk, no server process |
| **Cost** | Free |
| **Scale ceiling** | Suitable for 5–10 repos with <1M chunks. Beyond that, use Azure AI Search. |

**SQLite schema:**

```sql
-- Main chunks table
CREATE TABLE chunks (
    id                TEXT PRIMARY KEY,
    repo_id           TEXT NOT NULL,
    file_path         TEXT NOT NULL,
    language          TEXT,
    content           TEXT NOT NULL,
    summary           TEXT,
    start_line        INTEGER,
    end_line          INTEGER,
    token_count       INTEGER,
    parent_scope      TEXT,
    node_type         TEXT,
    imports           TEXT,            -- JSON array
    content_hash      TEXT NOT NULL,
    commit_sha        TEXT,
    embedding_model   TEXT,
    indexed_at        TEXT NOT NULL
);

-- FTS5 for BM25 search
CREATE VIRTUAL TABLE chunks_fts USING fts5(
    content, summary, file_path,
    content=chunks, content_rowid=rowid
);

-- sqlite-vec for vector search
CREATE VIRTUAL TABLE chunks_content_vec USING vec0(
    id TEXT PRIMARY KEY,
    content_vector FLOAT[1024]         -- dimensions match embedding model
);

CREATE VIRTUAL TABLE chunks_summary_vec USING vec0(
    id TEXT PRIMARY KEY,
    summary_vector FLOAT[1024]
);
```

The `SQLiteRetriever` implements RRF in Python by querying FTS5 for BM25 scores and sqlite-vec for vector scores, then fusing them with the same `rrf_k` parameter as the Azure backend. This keeps retrieval results comparable across backends.

See **ADR-005** for the full decision record.

### 3.4 Incremental Indexing

The pipeline must not reprocess unchanged code. The strategy:

1. **Repo Sync** runs `git diff --name-status` against the last indexed commit SHA (stored in PostgreSQL `repos` table).
2. Only changed files are sent to the Chunker.
3. The Chunker produces chunks with a `content_hash` (SHA-256 of the chunk text).
4. The Embedder checks the `chunk_cache` table: if `(content_hash, model_id)` exists, reuse the cached embedding vector. No API call.
5. The Summarizer checks the `summary_cache` table: if `(content_hash, prompt_version)` exists, reuse the cached summary. No LLM call.
6. The IndexWriter upserts by `chunk_id` (idempotent). On file deletion, it removes all chunks matching `(repo_id, file_path)`.

This means a no-op incremental run (no files changed) costs zero embedding/LLM API calls. A small edit re-chunks one file, recomputes only the changed chunks' embeddings, and upserts them.

See **ADR-004**.

### 3.5 Index Schema

Directly from PRD section 5.5, implemented as an Azure AI Search index:

```
Fields:
  id                 : Edm.String        (key, filterable)
  repo_id            : Edm.String        (filterable)
  file_path          : Edm.String        (filterable, searchable)
  language           : Edm.String        (filterable)
  content            : Edm.String        (searchable — BM25)
  summary            : Edm.String        (searchable — BM25)
  start_line         : Edm.Int32
  end_line           : Edm.Int32
  token_count        : Edm.Int32
  parent_scope       : Edm.String        (filterable)
  node_type          : Edm.String        (filterable)
  imports            : Collection(Edm.String)
  content_hash       : Edm.String        (filterable)
  commit_sha         : Edm.String        (filterable)
  embedding_model    : Edm.String        (filterable)
  content_vector     : Collection(Edm.Single)  (HNSW, cosine, dimensions per model)
  summary_vector     : Collection(Edm.Single)  (HNSW, cosine, dimensions per model)
  indexed_at         : Edm.DateTimeOffset (filterable, sortable)

Vector search configuration:
  algorithm          : HNSW
  m                  : 4
  efConstruction     : 400
  efSearch           : 500
  metric             : cosine
```

The `summary_vector` field is nullable — populated only when the summarizer strategy is not `none`. The `embedding_model` field allows migration between models: filter on the old model, recompute, upsert.

### 3.6 Configuration System

One YAML file defines a complete pipeline run. The PRD's section 7 example is the canonical format. Key architectural points:

- **Environment variable interpolation:** `${AZURE_SEARCH_SERVICE}` in YAML resolves from env vars at load time. Secrets never appear in config files.
- **Config validation:** `codesearch config validate` checks schema, required fields, strategy IDs, and connectivity (can we reach the search service? the embedding API?).
- **Config snapshots:** Every indexing and eval run stores a frozen copy of the resolved config in the metadata DB. Reproducibility is non-negotiable.
- **Multiple configs:** Different YAML files for different experiments. The CLI takes `--config path/to/config.yaml`.

**(Updated 2026-05-13)** The configuration now includes `index.backend` to select the storage backend:

```yaml
index:
  backend: "sqlite"          # or "azure_search"
  # SQLite-specific (used when backend=sqlite)
  sqlite_path: "./data/index.db"
  # Azure AI Search-specific (used when backend=azure_search)
  search_service: "${AZURE_SEARCH_SERVICE}"
  index_name: "code-search-experiment-01"
  vector_config:
    algorithm: "hnsw"
    m: 4
    ef_construction: 400
    ef_search: 500
    metric: "cosine"
```

When `backend: sqlite`, all Azure-specific fields are ignored and no Azure credentials are required. The system ships with a `configs/local-default.yaml` that sets `backend: sqlite` and uses sensible local defaults.

### 3.7 Metadata Database (PostgreSQL)

Schema per PRD section 6:

```
repos
  repo_id            TEXT PRIMARY KEY
  url                TEXT NOT NULL
  branch             TEXT NOT NULL
  last_indexed_sha   TEXT
  last_indexed_at    TIMESTAMPTZ
  status             TEXT DEFAULT 'new'

indexing_runs
  run_id             UUID PRIMARY KEY DEFAULT gen_random_uuid()
  repo_id            TEXT REFERENCES repos(repo_id)
  started_at         TIMESTAMPTZ NOT NULL
  completed_at       TIMESTAMPTZ
  files_processed    INT
  chunks_created     INT
  embeddings_computed INT
  embeddings_cached  INT
  cost_estimate      DECIMAL(10,4)
  config_snapshot    JSONB NOT NULL

chunk_cache
  content_hash       TEXT NOT NULL
  embedding_model    TEXT NOT NULL
  embedding_vector   VECTOR           -- pgvector extension, for cache only
  created_at         TIMESTAMPTZ DEFAULT now()
  PRIMARY KEY (content_hash, embedding_model)

summary_cache
  content_hash       TEXT NOT NULL
  prompt_version     TEXT NOT NULL
  summary_text       TEXT NOT NULL
  model_id           TEXT NOT NULL
  created_at         TIMESTAMPTZ DEFAULT now()
  PRIMARY KEY (content_hash, prompt_version)

eval_runs
  run_id             UUID PRIMARY KEY DEFAULT gen_random_uuid()
  config_snapshot    JSONB NOT NULL
  dataset_version    TEXT NOT NULL
  metrics_json       JSONB NOT NULL
  created_at         TIMESTAMPTZ DEFAULT now()

eval_judgments
  judgment_id        UUID PRIMARY KEY DEFAULT gen_random_uuid()
  query_text         TEXT NOT NULL
  chunk_id           TEXT NOT NULL
  relevance_score    INT NOT NULL CHECK (relevance_score BETWEEN 0 AND 3)
  judged_by          TEXT NOT NULL
  created_at         TIMESTAMPTZ DEFAULT now()
```

Note: We use `pgvector` in PostgreSQL *only* for the embedding cache table, not for search. The search index lives in Azure AI Search or SQLite (see Section 3.3). This is intentional — pgvector is perfect for a key-value lookup by `(content_hash, model_id)`, and we're already paying for PostgreSQL. In local mode, the metadata/cache tables also live in SQLite (same or separate DB file).

---

### 3.8 Unified Application Architecture (Added 2026-05-13)

There is **one web application** that runs in both local and Azure-deployed modes. This is not two apps — it is one app with pluggable backends.

```
┌───────────────────────────────────────────────────────────────────┐
│                        codesearch serve                          │
│                                                                  │
│  ┌─────────────────────┐     ┌──────────────────────────────┐   │
│  │   React Frontend    │────▶│   FastAPI Backend             │   │
│  │   (Vite SPA)        │     │                              │   │
│  │                     │     │  /api/query      → Retriever │   │
│  │  • Search UI        │     │  /api/pipeline   → Pipeline  │   │
│  │  • Pipeline Viz     │     │  /api/config     → Config    │   │
│  │  • Strategy Picker  │     │  /api/eval       → EvalRun   │   │
│  │  • Results Display  │     │  /api/backends   → Discovery │   │
│  └─────────────────────┘     └───────────┬──────────────────┘   │
│                                          │                       │
│                              ┌───────────┴───────────┐           │
│                              │  Backend Registry     │           │
│                              │                       │           │
│                              │  if backend=sqlite:   │           │
│                              │    SQLiteWriter       │           │
│                              │    SQLiteRetriever    │           │
│                              │    SQLiteMetadataDB   │           │
│                              │                       │           │
│                              │  if backend=azure:    │           │
│                              │    AzureSearchWriter  │           │
│                              │    AzureRetriever     │           │
│                              │    PostgresMetadataDB │           │
│                              └───────────────────────┘           │
└───────────────────────────────────────────────────────────────────┘
```

**Shared components** (identical code in local and Azure modes):
- React frontend (search UI, pipeline visualization, strategy picker, results display)
- FastAPI routes and API contracts
- Pipeline orchestrator (sync → chunk → summarize → embed → write)
- All strategy implementations (chunkers, summarizers, embedders, rankers)
- Configuration system (YAML loading, validation, env var interpolation)
- Eval harness

**Mode-specific components** (selected by config, behind interfaces):
- `IndexWriter` implementation: `SQLiteWriter` or `AzureSearchWriter`
- `Retriever` implementation: `SQLiteRetriever` or `AzureSearchRetriever`
- Metadata store: SQLite file or PostgreSQL
- Cache store: SQLite file or PostgreSQL

**Backend discovery endpoint:** `/api/backends` returns which backends are available and which is active. The UI uses this to show/hide Azure-specific options (e.g., Azure AI Search semantic ranker is not available in SQLite mode).

**Key invariant:** Zero code duplication between "local" and "Azure." The `Dockerfile` and Azure deployment scripts serve the same application with different environment variables and config YAML.

See **ADR-006** for the full decision record.

### 3.9 Pipeline Visualization UI (Added 2026-05-13)

The web application includes an interactive pipeline visualization. This is a visual wrapper around the existing pipeline orchestrator — no separate pipeline code.

```
┌─────────────────────────────────────────────────────────────┐
│                   Pipeline Visualization                     │
│                                                              │
│  ┌─────────┐   ┌─────────┐   ┌───────────┐   ┌──────────┐ │
│  │  Sync   │──▶│  Chunk  │──▶│ Summarize │──▶│  Embed   │ │
│  │         │   │         │   │           │   │          │ │
│  │ [repo]  │   │[strategy│   │[strategy  │   │[strategy │ │
│  │ [branch]│   │ picker] │   │ picker]   │   │ picker]  │ │
│  └─────────┘   └─────────┘   └───────────┘   └──────────┘ │
│                                                     │       │
│                                               ┌─────▼────┐ │
│       Status: ████████░░ 78%                  │  Write   │ │
│       Stage: Embedding (batch 42/54)          │          │ │
│       Elapsed: 3m 22s                         │[backend  │ │
│                                               │ picker]  │ │
│                                               └──────────┘ │
│                                                              │
│  [▶ Run Pipeline]  [⏹ Cancel]  [📊 View Results]           │
└─────────────────────────────────────────────────────────────┘
```

**Features:**
- **Stage visualization:** Each pipeline stage (sync, chunk, summarize, embed, write) shown as a node in a directed graph.
- **Strategy pickers:** Interactive dropdowns on each stage to select the strategy (e.g., `tree_sitter_function` vs. `fixed_size` for the Chunker). Changes update the in-memory config for the next run.
- **Backend picker:** The Write stage shows the selected index backend (SQLite or Azure AI Search). Users can switch backends here.
- **Live progress:** During a pipeline run, each stage shows its progress (files processed, chunks created, embeddings computed, cache hits). Progress updates stream via Server-Sent Events (SSE) from FastAPI.
- **Run history:** Previous runs with their configs and metrics are listed for comparison.
- **Results view:** After a pipeline run completes, the user can immediately search the index and inspect results.

**Implementation notes:**
- The pipeline orchestrator emits progress events via a callback hook. The FastAPI server wraps these as SSE events. No WebSocket complexity.
- The UI does not modify pipeline code. It constructs a config dict from user selections and passes it to the same `Pipeline.run(config)` method the CLI uses.
- Strategy options are discovered from the registries (`CHUNKER_REGISTRY`, `SUMMARIZER_REGISTRY`, etc.) via the `/api/config/strategies` endpoint.

See **ADR-007** for the full decision record.

### 3.10 Local-First Experiment Workflow (Added 2026-05-13)

The minimal local experiment loop requires **only Python and git** — no Azure account, no API keys (if using a local/free embedding model):

```
$ git clone <this repo>
$ pip install -e .
$ codesearch serve
  → Opens browser to http://localhost:8000

In the UI:
1. Add a repo URL (e.g., https://github.com/pallets/flask)
2. Pipeline Viz shows: Sync → Chunk → Summarize → Embed → Write
3. Select strategies per stage (defaults are sensible)
4. Backend defaults to SQLite (no config needed)
5. Click "Run Pipeline"
6. Watch progress in real-time
7. When done, search immediately from the same UI
```

For embedding in local mode, users can:
- Use an OpenAI-compatible local model (e.g., via `ollama` or HuggingFace TEI) pointed at by `embedder.api_endpoint` in config
- Use a cloud embedding API if they have a key (the embedder strategies work identically regardless of backend)
- Skip embedding and use BM25-only retrieval (FTS5 in SQLite, keyword search in Azure AI Search)

The SQLite database file lives at `./data/index.db` by default. It's gitignored, portable, and can be shared as a file.

---

## 4. Component Interfaces

These are the contracts between pipeline stages. Each data type is a Python dataclass or TypedDict.

### 4.1 Data Types

```python
@dataclass
class FileRecord:
    repo_id: str
    file_path: str
    language: str
    content: str
    change_type: str          # added | modified | deleted | renamed
    commit_sha: str

@dataclass
class Chunk:
    chunk_id: str             # SHA-256(repo_id + file_path + chunk_index)
    repo_id: str
    file_path: str
    language: str
    content: str
    start_line: int
    end_line: int
    token_count: int
    content_hash: str         # SHA-256(content)
    metadata: ChunkMetadata

@dataclass
class ChunkMetadata:
    parent_scope: str         # e.g. "class UserService"
    node_type: str            # e.g. "function_definition"
    imports: list[str]

@dataclass
class Summary:
    chunk_id: str
    summary_text: str
    summary_hash: str         # SHA-256(summary_text)
    model_id: str
    summary_version: str

@dataclass
class ScoredChunk:
    chunk: Chunk
    score: float
    source: str               # which retriever contributed this result

@dataclass
class EvalResult:
    run_id: str
    config_snapshot: dict
    dataset_version: str
    metrics: dict             # MRR, NDCG@5, NDCG@10, Recall@10, etc.
    per_query_scores: list[dict]
    created_at: str
```

### 4.2 Stage Contracts (Updated 2026-05-13)

```
RepoSyncer.sync(config) → list[FileRecord]
   ↓
Chunker.chunk(file_record, config) → list[Chunk]
   ↓
Summarizer.summarize(chunk, config) → Summary          # may be no-op
   ↓
Embedder.embed(texts, config) → list[list[float]]      # content-hash checked before call
   ↓
IndexWriter.write(chunks, summaries, embeddings, config) → WriteReport
   │   ├── AzureSearchWriter   (when backend=azure_search)
   │   └── SQLiteWriter        (when backend=sqlite)
   ↓ (query time)
Retriever.retrieve(query, config) → list[ScoredChunk]
   │   ├── AzureSearchRetriever (when backend=azure_search)
   │   └── SQLiteRetriever      (when backend=sqlite)
   ↓
Ranker.rank(query, candidates, config) → list[ScoredChunk]
```

The pipeline orchestrator chains these. Each stage is independently testable. The backend selection happens at the IndexWriter and Retriever level — all upstream stages (Chunker, Summarizer, Embedder) are backend-agnostic.

---

## 5. Architecture Decision Records

### ADR-001: Python as Primary Language

**Status:** Accepted
**Date:** 2026-05-12
**Context:** The PRD requires tree-sitter AST parsing, embedding API integration, and scientific eval metrics. The team needs to iterate fast on an experiment platform.
**Decision:** Python 3.12+ for all pipeline, CLI, and API code. React for the frontend (Ash's call).
**Consequences:**
- (+) Best ecosystem support for tree-sitter, embedding APIs, and eval metrics.
- (+) Fast iteration for experiments. Easy to prototype new strategies.
- (+) FastAPI gives auto-generated OpenAPI docs for the query API.
- (−) Python is slower than compiled languages for CPU-bound work. Acceptable for MVP — the bottleneck is API calls, not local compute.
- (−) If this graduates to production, hot paths (chunking, token counting) may need rewriting.

### ADR-002: Azure AI Search as Vector Store

**Status:** Accepted
**Date:** 2026-05-12
**Context:** The PRD requires hybrid search (BM25 + vector via RRF). The alternatives are Azure AI Search (managed) and pgvector (self-managed on our existing PostgreSQL instance).
**Decision:** Azure AI Search for all search operations. pgvector used only for the embedding cache in PostgreSQL.
**Consequences:**
- (+) Native hybrid search with built-in RRF — zero custom fusion code.
- (+) Multi-vector fields (content + summary) with independent HNSW indexes.
- (+) Built-in semantic ranker as a reranking strategy option.
- (+) Managed service — no index tuning, no vacuum, no replica management.
- (−) Free tier is limited (50MB, 3 indexes). Basic tier is ~$75/mo. Acceptable for MVP budget.
- (−) Vendor lock-in. Mitigated by the strategy pattern — `IndexWriter` and `Retriever` are behind interfaces. A pgvector implementation could be added later.
- (−) Less control over scoring internals than a self-managed solution.

### ADR-003: Strategy Pattern for Swappable Components

**Status:** Accepted
**Date:** 2026-05-12
**Context:** The PRD's core requirement is experimentation. Every pipeline stage must be swappable to test hypotheses. The question is the mechanism: dependency injection framework, plugin system, or simple registry.
**Decision:** Python `Protocol` classes define interfaces. Implementations are registered in plain dictionaries. The YAML config names a `strategy_id`; a factory function resolves it.
**Consequences:**
- (+) Zero framework overhead. A developer adds a new strategy by writing a class and adding one line to a dict.
- (+) Fully type-checked with mypy.
- (+) Easy to test — mock any strategy with a fake that conforms to the protocol.
- (−) No dynamic plugin loading from external packages. Acceptable — all strategies live in the same repo for the MVP.
- (−) No runtime strategy hot-swapping. Acceptable — rerun the CLI with a different config file.

### ADR-004: Incremental Indexing via Content Hashing

**Status:** Accepted
**Date:** 2026-05-12
**Context:** Embedding and summarization API calls are the dominant cost. Re-indexing a large repo on every commit is wasteful. The PRD requires incremental updates.
**Decision:** Three-layer dedup: (1) git-diff at the file level, (2) content-hash at the chunk level for embedding reuse, (3) content-hash + prompt-version at the summary level for summary reuse. All caches live in PostgreSQL.
**Consequences:**
- (+) Incremental re-indexing of unchanged code costs zero API calls.
- (+) Switching embedding models invalidates only the embedding cache (different `model_id` key), not the summary cache.
- (+) Chunk ID is deterministic — `SHA-256(repo_id + file_path + chunk_index)` — so upserts are idempotent.
- (−) Changing a chunking strategy invalidates all chunks for affected files (different chunk boundaries → different content hashes). Acceptable — strategy changes are expected to trigger full reindex.
- (−) PostgreSQL cache tables grow over time. Add a TTL cleanup job post-MVP.

### ADR-005: Dual Storage Backend — Azure AI Search + SQLite (Added 2026-05-13)

**Status:** Accepted
**Date:** 2026-05-13
**Context:** Drew requested that the system run fully locally without any Azure dependency. Developers should be able to clone the repo and experiment immediately. The existing architecture assumes Azure AI Search as the only index backend, which requires an Azure subscription and deployed infrastructure before any code search experiments can begin.
**Decision:** Implement two index backends behind the same strategy interfaces (`IndexWriter`, `Retriever`). Azure AI Search remains for cloud-deployed and remote experiments. SQLite + sqlite-vec + FTS5 provides a completely local alternative. The backend is selected via a single config field (`index.backend: "sqlite" | "azure_search"`). RRF fusion in the SQLite backend is implemented in Python to match Azure AI Search's hybrid behavior.
**Consequences:**
- (+) Zero-Azure onboarding: `pip install`, `codesearch serve`, experiment.
- (+) Same strategy interfaces mean all pipeline code (chunkers, summarizers, embedders, rankers) works identically regardless of backend.
- (+) SQLite index files are portable — share an experiment by sharing a `.db` file.
- (+) Backend comparison: run the same eval dataset against both backends to validate that SQLite retrieval quality is comparable.
- (−) SQLite hybrid search requires manual RRF implementation. More code to maintain than the native Azure AI Search hybrid.
- (−) sqlite-vec is newer and less battle-tested than Azure AI Search HNSW. Acceptable for an experiment platform.
- (−) SQLite scales to ~1M chunks comfortably. Beyond that, Azure AI Search is recommended. This is documented.
- (−) Some Azure AI Search features (semantic ranker, native multi-field RRF) have no SQLite equivalent. The Ranker strategy falls back to `cross_encoder` or `passthrough` in local mode.

### ADR-006: Unified Local/Azure Application Architecture (Added 2026-05-13)

**Status:** Accepted
**Date:** 2026-05-13
**Context:** An early design consideration was whether to build separate apps for local experimentation (CLI-only) and Azure deployment (web UI). Drew explicitly rejected this: "This is NOT two separate apps — it's one app with pluggable backends."
**Decision:** One web application (React frontend + FastAPI backend) that runs identically in local and Azure modes. `codesearch serve` starts the same server everywhere. Configuration determines which backends are available. No code duplication between modes. The Docker image for Azure deployment contains the same application code as local development.
**Consequences:**
- (+) One codebase to maintain. Bug fixes and features apply to both modes automatically.
- (+) Developers test the exact same UI locally that runs in Azure.
- (+) Simpler CI/CD — build once, deploy anywhere.
- (+) The `/api/backends` discovery endpoint lets the UI adapt gracefully (hide Azure-only features in local mode).
- (−) The React frontend adds a build step (Vite). Developers need Node.js for frontend development (but not for backend-only work — the built frontend is bundled).
- (−) Some features are backend-specific (Azure semantic ranker). The UI must handle "not available in this mode" states.

### ADR-007: Interactive Pipeline Visualization (Added 2026-05-13)

**Status:** Accepted
**Date:** 2026-05-13
**Context:** The CLI-driven experiment workflow (`codesearch index --config experiment.yaml`) requires editing YAML files to change strategies and re-running commands. Drew wants a visual, interactive way to configure and run pipeline experiments — especially for team members who aren't comfortable editing YAML.
**Decision:** The web UI includes a pipeline visualization page. Each pipeline stage is shown as a visual node. Users select strategies per stage via dropdowns, choose the index backend, and click "Run." Progress streams via SSE. The visualization reuses the exact same pipeline code — it constructs a config dict from UI selections and calls `Pipeline.run(config)`. No separate pipeline implementation.
**Consequences:**
- (+) Lower barrier to experimentation. Any team member can try different strategies without touching config files.
- (+) Live progress visibility — watch embeddings compute, see cache hit rates in real-time.
- (+) Pipeline configuration and results in one place — run, then search, then evaluate, all in the browser.
- (+) Strategy discovery is automatic — the UI reads from the registries, so new strategies appear in the UI as soon as they're registered in code.
- (−) SSE progress streaming adds complexity to the FastAPI server (async generator endpoints).
- (−) Frontend state management for pipeline runs requires careful design (Ash's domain).
- (−) The UI cannot expose every possible config option. Power users will still edit YAML for advanced configurations.

---

## 6. Project Structure (Updated 2026-05-13)

```
code-search/
├── docs/
│   ├── prd-code-search-mvp.md
│   └── plan/
│       ├── roadmap.md
│       └── architecture.md          ← this document
├── infra/
│   ├── main.bicep                   ← Brett's Step 0 foundation
│   ├── modules/
│   │   ├── search.bicep
│   │   ├── postgres.bicep
│   │   ├── storage.bicep
│   │   └── ai-foundry.bicep
│   └── parameters/
│       ├── dev.bicepparam
│       └── prod.bicepparam
├── src/
│   └── codesearch/
│       ├── __init__.py
│       ├── cli.py                   ← click CLI entrypoint
│       ├── config.py                ← YAML config loader + validation
│       ├── models.py                ← dataclasses (Chunk, Summary, etc.)
│       ├── pipeline.py              ← orchestrator (sync → chunk → summarize → embed → write)
│       ├── db.py                    ← PostgreSQL connection + cache operations
│       ├── local_db.py              ← SQLite metadata/cache for local mode (Added 2026-05-13)
│       ├── sync/
│       │   ├── __init__.py
│       │   └── git_syncer.py        ← repo clone, pull, diff
│       ├── chunkers/
│       │   ├── __init__.py          ← CHUNKER_REGISTRY
│       │   ├── base.py              ← ChunkerStrategy protocol
│       │   ├── fixed_size.py
│       │   ├── tree_sitter_function.py
│       │   ├── tree_sitter_class.py
│       │   ├── file_level.py
│       │   └── hybrid.py
│       ├── summarizers/
│       │   ├── __init__.py          ← SUMMARIZER_REGISTRY
│       │   ├── base.py
│       │   ├── none.py
│       │   ├── llm_summary.py
│       │   └── docstring_extract.py
│       ├── embedders/
│       │   ├── __init__.py          ← EMBEDDER_REGISTRY
│       │   ├── base.py
│       │   ├── openai_embedder.py
│       │   ├── voyage_embedder.py
│       │   └── custom_embedder.py
│       ├── index/
│       │   ├── __init__.py          ← INDEX_WRITER_REGISTRY (Updated 2026-05-13)
│       │   ├── base.py              ← IndexWriterStrategy protocol (Added 2026-05-13)
│       │   ├── azure_search_writer.py  ← Azure AI Search upsert/delete (renamed from writer.py)
│       │   ├── sqlite_writer.py     ← SQLite + sqlite-vec upsert/delete (Added 2026-05-13)
│       │   └── schema.py            ← index schema definition
│       ├── search/
│       │   ├── __init__.py          ← RETRIEVER_REGISTRY (Updated 2026-05-13)
│       │   ├── base.py              ← RetrieverStrategy protocol (Added 2026-05-13)
│       │   ├── azure_search_retriever.py  ← Azure AI Search retrieval (renamed from retriever.py)
│       │   ├── sqlite_retriever.py  ← SQLite FTS5 + sqlite-vec retrieval (Added 2026-05-13)
│       │   └── ranker.py            ← RANKER_REGISTRY + implementations
│       ├── eval/
│       │   ├── __init__.py
│       │   ├── harness.py           ← eval runner
│       │   └── metrics.py           ← MRR, NDCG, Recall computation
│       └── server/
│           ├── __init__.py
│           ├── app.py               ← FastAPI app
│           ├── routes.py            ← query + eval endpoints
│           ├── pipeline_routes.py   ← pipeline run + progress SSE (Added 2026-05-13)
│           └── backend_routes.py    ← backend discovery endpoint (Added 2026-05-13)
├── frontend/                        ← React SPA (Added 2026-05-13)
│   ├── package.json
│   ├── vite.config.ts
│   ├── src/
│   │   ├── App.tsx
│   │   ├── main.tsx
│   │   ├── components/
│   │   │   ├── SearchView.tsx       ← search input, filters, results
│   │   │   ├── PipelineViz.tsx      ← pipeline visualization + strategy pickers
│   │   │   ├── PipelineStage.tsx    ← individual stage node component
│   │   │   ├── StrategyPicker.tsx   ← dropdown for strategy selection
│   │   │   ├── ProgressBar.tsx      ← live pipeline progress
│   │   │   └── ResultCard.tsx       ← search result display
│   │   ├── hooks/
│   │   │   ├── usePipelineRun.ts    ← SSE hook for pipeline progress
│   │   │   └── useBackends.ts       ← backend discovery hook
│   │   └── api/
│   │       └── client.ts            ← API client for FastAPI backend
│   └── public/
├── eval/
│   ├── dataset.json                 ← curated eval query-result pairs
│   └── results/                     ← eval run outputs
├── configs/
│   ├── default.yaml                 ← default pipeline config (Azure mode)
│   ├── local-default.yaml           ← local-mode config (SQLite, Added 2026-05-13)
│   └── experiments/                 ← per-experiment config variations
├── data/                            ← local runtime data (gitignored, Added 2026-05-13)
│   └── index.db                     ← SQLite index (created at runtime)
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── pyproject.toml
├── Dockerfile                       ← unified image for local + Azure (Added 2026-05-13)
├── README.md
└── .env.example
```

---

## 7. Step 0: Infrastructure Foundation

Brett is delivering the Bicep foundation as the first deliverable (Week 0). The architecture is designed to deploy incrementally onto this foundation:

**Step 0 scope (Brett):**
- Resource group
- Azure AI Search (Free or Basic tier)
- Azure Database for PostgreSQL (Flexible, B1ms)
- Azure Blob Storage (Standard LRS)
- Managed identity for service-to-service auth
- Parameter files for dev environment

**What Step 0 does NOT include:**
- AI Foundry / OpenAI deployment (added in Phase 1 when embedding work starts)
- Container Apps (not needed until post-MVP production)
- Service Bus (not needed for MVP — CLI-driven, no async)

The pipeline code (Phase 1+) is designed to work with local development first (using connection strings from deployed services) and deploy to Azure compute later. Brett provisions the data plane; the team writes application code that connects to it.

---

## 8. What We're Not Building Yet (Updated 2026-05-13)

Per the PRD section 12 and my responsibility to keep scope tight:

- **No microservices.** The pipeline is a CLI or a single FastAPI process. Same code, both paths.
- **No message queues.** Service Bus is in the PRD for future work. MVP is synchronous.
- **No container orchestration.** Run locally or on a VM. Container Apps comes post-MVP.
- **No auth.** The query UI is an internal tool. No login page.
- **No GPU infrastructure.** Use API-based embedding models. Self-hosted models are post-MVP.
- **No real-time ingestion.** Pipeline runs are triggered manually (via CLI or the UI's "Run" button).
- **No separate local vs. cloud apps.** (Added 2026-05-13) One application, two backends. If someone proposes "let's build a separate local tool," point them at ADR-006.

If someone proposes adding any of the above during MVP, the answer is: **we're not building that yet.** Prove retrieval quality first.

---

## 9. Open Questions (Updated 2026-05-13)

These need resolution during Phase 1:

1. **Token counting strategy:** `tiktoken` for OpenAI models, but Voyage and Jina use different tokenizers. Do we approximate with tiktoken universally, or load per-model tokenizers? Parker to investigate.
2. **tree-sitter grammar coverage:** Which languages do we support day one? Python, TypeScript, JavaScript, Rust, Go, C# seem right for the PRD's target repos. Parker to validate.
3. **Eval dataset bootstrap:** Where do the first 100 query-result pairs come from? Kane to propose a methodology — LLM-generated seed set + manual curation seems likely.
4. **Summary embedding concatenation:** When `embed_target: both`, do we concatenate `content + summary` into one text and embed, or embed separately into `content_vector` and `summary_vector`? Kane to test both approaches.
5. **(Added 2026-05-13) sqlite-vec dimension handling:** sqlite-vec requires fixed dimensions declared at table creation. If we switch embedding models (different dimensions), we need to recreate the virtual table. Determine if this is acceptable or if we need a dimension-agnostic wrapper. Parker to investigate.
6. **(Added 2026-05-13) Local embedding default:** What's the recommended local embedding model for zero-API-key experiments? Options: `ollama` with `nomic-embed-text`, HuggingFace `sentence-transformers` via TEI, or skip embeddings and use BM25-only. Kane to recommend.
7. **(Added 2026-05-13) Frontend build integration:** How do we bundle the built React frontend into the Python package for `pip install` distribution? Options: include built assets in `sdist`/`wheel`, or require `npm run build` as a separate step. Ash to propose.

---

*This document is the starting point, not the final word. As the team delivers each phase, we'll update decisions here and record new ADRs as needed.*
