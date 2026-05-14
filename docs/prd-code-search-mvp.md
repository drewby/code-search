# Code Search Platform — Product Requirements Document

**Status:** Draft
**Version:** 0.1
**Date:** May 2026

---

## 1. Purpose

Build an MVP code search platform that indexes public GitHub repositories, chunks code using AST-aware strategies, generates natural language summaries, computes embeddings, stores results in Azure AI Search, and exposes a hybrid retrieval pipeline with a human-facing query interface and an automated evaluation harness.

The primary goal is experimentation, not production. Every stage of the pipeline — chunking, summarization, embedding, retrieval, and ranking — must be componentized so strategies can be swapped, measured, and compared without rebuilding the system.

---

## 2. What This Is Not

This MVP does not include multi-tenancy, authentication, authorization, permission filtering, billing, user management, or production SLAs. It operates on public GitHub repositories only. It is a research and validation tool that proves retrieval quality and pipeline architecture before committing to production infrastructure.

---

## 3. Success Criteria

The MVP is successful when the team can:

1. Point the system at 5–10 public GitHub repos of varying sizes (small: <10K LOC, medium: 50–100K LOC, large: 500K+ LOC) and have them fully indexed within a configurable time budget.
2. Run a curated evaluation dataset of 100+ query-result pairs and produce MRR, NDCG@10, and Recall@100 scores automatically.
3. Swap any pipeline component (chunking strategy, embedding model, retrieval method, ranking approach) and re-run the evaluation to measure the delta.
4. Use the query interface to issue natural language and keyword searches, inspect ranked results with source context, and record relevance judgments that feed back into the evaluation dataset.
5. Demonstrate that hybrid search (BM25 + vector + RRF) outperforms either method alone on the evaluation dataset.

---

## 4. Architecture Overview

The system is organized as a pipeline of discrete, replaceable stages connected by well-defined interfaces. Each stage reads from and writes to a known contract so implementations can be swapped independently.

```
┌─────────────┐    ┌──────────────┐    ┌────────────────┐    ┌───────────┐    ┌──────────────┐
│  Repo Sync  │───▶│   Chunker    │───▶│  Summarizer    │───▶│  Embedder │───▶│  Index Writer │
│  (GitHub)   │    │  (Strategy)  │    │  (Strategy)    │    │ (Strategy)│    │  (AI Search) │
└─────────────┘    └──────────────┘    └────────────────┘    └───────────┘    └──────────────┘
                                                                                      │
                                              ┌───────────────────────────────────────┘
                                              ▼
                                    ┌──────────────────┐    ┌──────────────┐
                                    │  Retriever       │───▶│  Ranker      │
                                    │  (Strategy)      │    │  (Strategy)  │
                                    └──────────────────┘    └──────────────┘
                                              │
                              ┌───────────────┼───────────────┐
                              ▼                               ▼
                    ┌──────────────────┐            ┌──────────────────┐
                    │  Query Interface │            │  Eval Harness    │
                    │  (Human)         │            │  (Automated)     │
                    └──────────────────┘            └──────────────────┘
```

---

## 5. Component Specifications

### 5.1 Repo Sync

**Purpose:** Clone or update public GitHub repos and detect which files changed.

**Inputs:** A configuration file listing GitHub repo URLs, target branches, and sync schedule/trigger.

**Behavior:**
- Clone repos to local or blob storage on first run.
- On subsequent runs, perform `git pull` and compute `git diff --name-status` against the last indexed commit SHA.
- Emit a changeset: list of added, modified, deleted, and renamed files with their full content.
- Store the last indexed commit SHA per repo in the metadata database.
- Filter out files that should not be indexed: binaries (by extension and magic bytes), vendored/generated directories (node_modules, dist, .git, vendor, __pycache__), files exceeding a configurable size limit (default: 1 MB), and minified JS/CSS.

**Configuration:**
- `repos`: list of `{url, branch, label}` objects
- `exclude_patterns`: glob patterns for files/directories to skip
- `max_file_size_bytes`: default 1,048,576
- `sync_mode`: `full` (re-clone) or `incremental` (git diff)

**Outputs:** Per-file records: `{repo_id, file_path, language, content, change_type, commit_sha}`

---

### 5.2 Chunker

**Purpose:** Split source files into semantically meaningful chunks suitable for embedding.

**Interface:** Each chunking strategy implements:
```
chunk(file_path: str, content: str, language: str, config: dict) → List[Chunk]
```

Where `Chunk` is:
```
{
  chunk_id: str,          # deterministic: SHA256(repo_id + file_path + chunk_index)
  repo_id: str,
  file_path: str,
  language: str,
  content: str,           # the chunk text
  start_line: int,
  end_line: int,
  token_count: int,
  content_hash: str,      # SHA256 of content, for embedding reuse
  metadata: {
    parent_scope: str,    # e.g. "class UserService"
    node_type: str,       # e.g. "function_definition", "class_declaration"
    imports: List[str],   # imports visible to this chunk
  }
}
```

**Strategies (swappable):**

| Strategy ID | Description | When to Use |
|---|---|---|
| `fixed_size` | Split every N tokens with M token overlap | Baseline comparison |
| `tree_sitter_function` | Parse with tree-sitter, emit one chunk per function/method, merge small siblings, split oversized nodes | Default / recommended |
| `tree_sitter_class` | Same as above but chunk at class level | Large OOP codebases |
| `file_level` | Entire file as one chunk (up to token limit) | Small files, config files |
| `hybrid` | tree-sitter for supported languages, fixed_size fallback for unsupported | Production path |

**Configuration per strategy:**
- `min_chunk_tokens`: default 50
- `max_chunk_tokens`: default 1000
- `overlap_tokens`: default 0 (for fixed_size: default 100)
- `tree_sitter_grammars_path`: path to compiled grammars

**Key behavior:**
- Each chunk must include enough context to be understood in isolation. The `parent_scope` and `imports` metadata help but the chunk text itself should be self-contained where possible.
- Content hashes enable embedding reuse: if a chunk's hash matches a previously embedded chunk, skip the embedding API call.

---

### 5.3 Summarizer

**Purpose:** Generate a natural language description of what each code chunk does. These summaries are embedded alongside (or instead of) the raw code to bridge the vocabulary gap between English queries and code syntax.

**Interface:**
```
summarize(chunk: Chunk, config: dict) → Summary
```

Where `Summary` is:
```
{
  chunk_id: str,
  summary_text: str,      # 1-3 sentence natural language description
  summary_hash: str,       # SHA256 of summary_text
  model_id: str,           # which LLM generated this
  summary_version: str,    # strategy version for cache invalidation
}
```

**Strategies (swappable):**

| Strategy ID | Description | Notes |
|---|---|---|
| `none` | Skip summarization, embed raw code only | Baseline |
| `llm_summary` | Send chunk to an LLM with a prompt asking for a functional description | Default. Greptile found +12% similarity improvement |
| `llm_summary_with_context` | Include file path, imports, and parent scope in the LLM prompt for richer summaries | Higher quality, higher cost |
| `docstring_extract` | Extract existing docstrings/comments as the summary, fall back to `llm_summary` if none exist | Lowest cost |

**Configuration:**
- `llm_model`: model identifier (e.g., `gpt-4o-mini`, `claude-sonnet-4-20250514`)
- `llm_endpoint`: API endpoint URL
- `prompt_template`: customizable prompt for summary generation
- `max_summary_tokens`: default 150
- `batch_size`: number of chunks per API call (for models supporting batch)
- `cache_summaries`: boolean, default true (reuse summaries for unchanged chunks)

**Cost consideration:** At ~150 output tokens per chunk and 2M chunks for a large codebase, LLM summarization is the most expensive pipeline step. The `none` and `docstring_extract` strategies exist to prove the pipeline cheaply before investing in full summarization. Caching by `content_hash + prompt_template_version` avoids re-summarizing unchanged code.

---

### 5.4 Embedder

**Purpose:** Convert chunk text (and/or summary text) into vector embeddings.

**Interface:**
```
embed(texts: List[str], config: dict) → List[Vector]
```

Where `Vector` is `List[float]` of length `dimensions`.

**Strategies (swappable):**

| Strategy ID | Model | Dimensions | Context | Hosting | Notes |
|---|---|---|---|---|---|
| `openai_v3_large` | text-embedding-3-large | 3072 | 8K | Azure AI Foundry | Simplest setup, proves pipeline |
| `openai_v3_small` | text-embedding-3-small | 1536 | 8K | Azure AI Foundry | Budget baseline |
| `voyage_3_5` | Voyage 3.5 | 1024 | 32K | Azure AI Foundry | Best on Foundry |
| `voyage_code_3` | Voyage Code 3 | 1024 | 32K | Voyage API | Best for code (not on Azure) |
| `jina_code` | Jina Code 0.5B | 768 | 8K | Azure Foundry / Self-host | Only code-specific model on Foundry |
| `bge_m3` | BGE-M3 | 1024 | 8K | Azure Foundry / Self-host | Dense + sparse output |
| `custom` | User-specified | Configurable | Configurable | Any OpenAI-compatible endpoint | For self-hosted models via TEI |

**Configuration:**
- `model_id`: which strategy to use
- `api_endpoint`: API URL
- `api_key_env`: environment variable name for the API key
- `dimensions`: output dimensions (for Matryoshka models, can be reduced)
- `batch_size`: chunks per API call (default 100)
- `max_retries`: default 3 with exponential backoff
- `rate_limit_rpm`: requests per minute cap
- `embed_target`: `code_only`, `summary_only`, or `both` (concatenate code + summary)

**Key behavior:**
- Check the content hash against the embedding cache before calling the API. If the hash exists with the same `model_id`, reuse the cached embedding.
- Log embedding cost per run (tokens consumed, API calls made, cache hit rate).
- Support Matryoshka dimension reduction: embed at full dimensions, then truncate and re-normalize for storage.

---

### 5.5 Index Writer

**Purpose:** Write chunks, metadata, summaries, and embeddings into Azure AI Search.

**Index schema:**
```
{
  id: str,                  # chunk_id
  repo_id: str,             # filterable
  file_path: str,           # filterable, searchable
  language: str,            # filterable
  content: str,             # BM25 searchable
  summary: str,             # BM25 searchable
  start_line: int,
  end_line: int,
  token_count: int,
  parent_scope: str,        # filterable
  node_type: str,           # filterable
  imports: Collection(str),
  content_hash: str,
  commit_sha: str,
  embedding_model: str,     # filterable (for model migration)
  content_vector: Collection(float),   # vector field, HNSW indexed
  summary_vector: Collection(float),   # vector field, HNSW indexed (if summaries enabled)
  indexed_at: DateTimeOffset
}
```

**Behavior:**
- Upsert documents by `id` (idempotent).
- On file deletion, remove all chunks matching `repo_id + file_path`.
- On file modification, delete old chunks for that file, insert new ones.
- Support batch uploads (Azure AI Search supports up to 1000 documents per batch).
- Track and log: documents written, documents deleted, batch errors, total indexing time.

**Configuration:**
- `search_service_name`: Azure AI Search service name
- `index_name`: target index
- `api_key_env`: environment variable for admin API key
- `vector_config`: HNSW parameters (m, efConstruction, efSearch, metric)

---

### 5.6 Retriever

**Purpose:** Given a query, retrieve candidate chunks using one or more retrieval strategies.

**Interface:**
```
retrieve(query: str, config: dict) → List[ScoredChunk]
```

Where `ScoredChunk` is `{chunk: Chunk, score: float, source: str}`.

**Strategies (swappable, composable):**

| Strategy ID | Description | Notes |
|---|---|---|
| `bm25_only` | Azure AI Search BM25 text search on content + summary fields | Baseline for keyword queries |
| `vector_only` | Azure AI Search vector search on content_vector field | Baseline for semantic queries |
| `vector_summary` | Vector search on summary_vector field | Tests Greptile's NL description hypothesis |
| `hybrid_rrf` | BM25 + vector search, merged via RRF (k=60) | Default / recommended |
| `hybrid_rrf_summary` | BM25 + content_vector + summary_vector, three-way RRF | Tests value of summary embeddings |
| `multi_vector_rrf` | Multiple embedding models, each with its own vector field, fused via RRF | Tests model ensembling |

**Configuration:**
- `strategy`: which retrieval strategy to use
- `top_k`: number of candidates to retrieve (default 100)
- `rrf_k`: RRF constant (default 60)
- `filters`: optional filters on `repo_id`, `language`, `file_path` prefix
- `query_embedding_model`: which embedder to use for the query vector (must match the index)

**Key behavior:**
- Log retrieval latency (total and per-sub-retriever).
- Return the `source` field on each result so the eval harness knows which retriever contributed it.

---

### 5.7 Ranker

**Purpose:** Re-score retrieved candidates to improve precision in the top-K results.

**Interface:**
```
rank(query: str, candidates: List[ScoredChunk], config: dict) → List[ScoredChunk]
```

**Strategies (swappable):**

| Strategy ID | Description | Notes |
|---|---|---|
| `passthrough` | No reranking, return candidates in retrieval order | Baseline |
| `cross_encoder` | Score each (query, chunk) pair with a cross-encoder model | Default. +5–15% NDCG at ~150ms |
| `llm_rerank` | Send top-N candidates to an LLM and ask it to rank them | Higher quality, higher latency and cost |
| `azure_semantic` | Use Azure AI Search's built-in semantic ranking | Simplest, no extra infrastructure |

**Configuration:**
- `strategy`: which ranking strategy to use
- `top_n_input`: how many candidates to rerank (default 50)
- `top_k_output`: how many results to return after reranking (default 10)
- `cross_encoder_model`: model name (default `cross-encoder/ms-marco-MiniLM-L-6-v2`)
- `cross_encoder_endpoint`: API endpoint for self-hosted cross-encoder

---

### 5.8 Evaluation Harness

**Purpose:** Automatically measure retrieval quality across the full pipeline using a curated dataset.

**Evaluation dataset format:**
```
[
  {
    "query_id": "q001",
    "query": "function that validates email addresses",
    "query_type": "conceptual",          # conceptual | navigational | dependency
    "expected_results": [
      {
        "file_path": "src/utils/validation.py",
        "function_name": "validate_email",
        "start_line": 42,
        "relevance": 3                   # 0=irrelevant, 1=marginal, 2=relevant, 3=highly relevant
      }
    ],
    "repo_id": "repo_001"
  }
]
```

**Metrics computed:**
- **MRR** (Mean Reciprocal Rank): primary metric, target 0.7+
- **NDCG@10**: ranking quality with graded relevance
- **NDCG@5**: tighter ranking quality
- **Recall@10**: practical quality (did the developer see it?)
- **Recall@100**: retrieval ceiling (can any reranker rescue it?)
- **Precision@10**: fraction of top-10 results that are relevant
- **Latency p50, p95, p99**: end-to-end query time

**Behavior:**
- Run the full evaluation dataset against a specified pipeline configuration (chunker + embedder + retriever + ranker).
- Produce a results report with per-query scores and aggregate metrics.
- Support A/B comparison: run the same dataset against two configurations and output a delta report.
- Store all evaluation runs with timestamps, configuration snapshots, and results for trend tracking.

**Configuration:**
- `eval_dataset_path`: path to the evaluation dataset JSON
- `pipeline_config`: full pipeline configuration to evaluate
- `output_path`: where to write results
- `compare_to`: optional path to a previous run for delta comparison

---

### 5.9 Query Interface

**Purpose:** A web-based UI that lets a human experiment with the search system, inspect results, and contribute relevance judgments to the evaluation dataset.

**Features:**
- Search input with query text field.
- Filter controls: repo, language, file path prefix.
- Strategy selector: dropdown to choose retrieval strategy and ranker at query time.
- Results display: ranked list of chunks with file path, language tag, line numbers, syntax-highlighted code, relevance score, and which retriever(s) contributed the result.
- Expand-in-context: click a result to see surrounding lines from the original file.
- Relevance feedback: thumbs up/down on each result, with an optional "highly relevant" flag. These judgments are appended to the evaluation dataset.
- Side-by-side comparison: run the same query against two configurations and display results side by side.
- Latency display: show total query time and per-stage breakdown (embed, retrieve, rank).
- Query history: log of recent queries with their configurations and results.

**Implementation:** Single-page web application. Can be a simple React app or server-rendered HTML. No authentication required for the MVP — this is an internal experimentation tool.

---

## 6. Metadata Database

A PostgreSQL database (Azure Database for PostgreSQL, Flexible Server, B1ms) stores pipeline state that is not part of the search index:

- **repos**: repo_id, url, branch, last_indexed_sha, last_indexed_at, status
- **indexing_runs**: run_id, repo_id, started_at, completed_at, files_processed, chunks_created, embeddings_computed, embeddings_cached, cost_estimate, config_snapshot
- **chunk_cache**: content_hash, embedding_model, embedding_vector (for cross-run embedding reuse)
- **summary_cache**: content_hash, prompt_version, summary_text, model_id
- **eval_runs**: run_id, config_snapshot, dataset_version, metrics_json, created_at
- **eval_judgments**: judgment_id, query_text, chunk_id, relevance_score, judged_by, created_at

---

## 7. Configuration System

All pipeline components are configured via a single YAML file that defines a named pipeline configuration. Multiple configurations can exist simultaneously for A/B comparison.

```yaml
pipeline:
  name: "experiment-voyage35-treesitter-hybrid"
  version: "1.0"

repos:
  - url: "https://github.com/microsoft/vscode"
    branch: "main"
    label: "large-typescript"
  - url: "https://github.com/pallets/flask"
    branch: "main"
    label: "medium-python"
  - url: "https://github.com/BurntSushi/ripgrep"
    branch: "master"
    label: "medium-rust"
  - url: "https://github.com/expressjs/express"
    branch: "master"
    label: "small-javascript"
  - url: "https://github.com/psf/requests"
    branch: "main"
    label: "small-python"

sync:
  mode: "incremental"
  max_file_size_bytes: 1048576
  exclude_patterns:
    - "**/node_modules/**"
    - "**/vendor/**"
    - "**/__pycache__/**"
    - "**/dist/**"
    - "**/*.min.js"
    - "**/*.min.css"

chunker:
  strategy: "tree_sitter_function"
  min_chunk_tokens: 50
  max_chunk_tokens: 1000
  overlap_tokens: 0

summarizer:
  strategy: "llm_summary"
  llm_model: "gpt-4o-mini"
  llm_endpoint: "${AZURE_OPENAI_ENDPOINT}"
  max_summary_tokens: 150
  cache_summaries: true

embedder:
  model_id: "voyage_3_5"
  api_endpoint: "${VOYAGE_API_ENDPOINT}"
  api_key_env: "VOYAGE_API_KEY"
  dimensions: 1024
  batch_size: 100
  embed_target: "both"

index:
  search_service: "${AZURE_SEARCH_SERVICE}"
  index_name: "code-search-experiment-01"
  vector_config:
    algorithm: "hnsw"
    m: 4
    ef_construction: 400
    ef_search: 500
    metric: "cosine"

retriever:
  strategy: "hybrid_rrf"
  top_k: 100
  rrf_k: 60

ranker:
  strategy: "cross_encoder"
  top_n_input: 50
  top_k_output: 10
  cross_encoder_model: "cross-encoder/ms-marco-MiniLM-L-6-v2"

eval:
  dataset_path: "./eval/dataset.json"
  output_path: "./eval/results/"
```

---

## 8. CLI Commands

The system exposes a CLI that drives all operations. Each command reads from the pipeline configuration.

| Command | Description |
|---|---|
| `codesearch sync` | Clone or update repos, emit changesets |
| `codesearch index` | Run full pipeline: chunk → summarize → embed → write index |
| `codesearch index --incremental` | Process only changed files since last indexed commit |
| `codesearch index --repo <label>` | Index a single repo |
| `codesearch eval` | Run evaluation harness against current configuration |
| `codesearch eval --compare <run_id>` | Run eval and compare against a previous run |
| `codesearch query "<text>"` | Execute a query from the command line, print ranked results |
| `codesearch serve` | Start the query interface web server |
| `codesearch stats` | Show index statistics: repos, files, chunks, embeddings, cost |
| `codesearch config validate` | Validate the pipeline configuration file |
| `codesearch cache clear` | Clear embedding and summary caches |

---

## 9. Observability

Every pipeline run logs structured metrics that enable comparison across configurations.

**Indexing metrics (per run):**
- Files processed, skipped, errored
- Chunks created (by strategy)
- Summaries generated vs. cache hits
- Embeddings computed vs. cache hits
- Embedding API tokens consumed
- Embedding API cost estimate
- Total indexing wall time
- Per-stage wall time (sync, chunk, summarize, embed, write)

**Query metrics (per query):**
- Total latency (end to end)
- Per-stage latency (embed query, retrieve, rank)
- Number of candidates retrieved
- Number of results returned
- Cache hit (query result cache, if implemented)
- Retrieval strategy used

**Evaluation metrics (per run):**
- MRR, NDCG@5, NDCG@10, Recall@10, Recall@100, Precision@10
- Per-query-type breakdown (conceptual, navigational, dependency)
- Latency percentiles (p50, p95, p99)
- Configuration snapshot for reproducibility
- Delta vs. previous run (if comparison specified)

All metrics are written to both structured log output (JSON lines) and the metadata database for trend visualization.

---

## 10. Experiment Workflow

The intended workflow for a typical experiment:

1. Define a hypothesis: "tree-sitter function-level chunking with Voyage 3.5 embeddings will outperform fixed-size chunking with OpenAI v3-large on MRR."
2. Create two pipeline configurations that differ only in the variable being tested.
3. Run `codesearch index` with configuration A.
4. Run `codesearch eval` → record baseline metrics.
5. Run `codesearch index` with configuration B (into a different index).
6. Run `codesearch eval --compare <run_A_id>` → get delta report.
7. Use `codesearch serve` to manually inspect queries where the two configurations disagree.
8. Record relevance judgments to expand the evaluation dataset.
9. Decide whether to adopt configuration B or iterate.

The system should make this loop fast — ideally under 1 hour for a 5-repo experiment including indexing and evaluation.

---

## 11. Azure Infrastructure (MVP)

| Component | Azure Service | SKU | Purpose |
|---|---|---|---|
| Embedding API | AI Foundry | Pay-per-token | Voyage 3.5 or OpenAI v3-large |
| Search Index | Azure AI Search | Free or Basic tier | Hybrid BM25 + vector storage |
| Metadata DB | Azure Database for PostgreSQL | Flexible B1ms | Pipeline state, caches, eval results |
| Blob Storage | Azure Blob Storage | Standard LRS | Git clones, eval datasets |
| Compute | Local dev machine or single Azure VM | Standard D4s v5 | Run CLI, workers, query interface |
| LLM (summaries) | Azure OpenAI | gpt-4o-mini | Chunk summarization |

**Estimated MVP cost:** $50–150/month for 5–10 repos. The dominant cost is embedding API calls during initial indexing; incremental updates are negligible.

---

## 12. Out of Scope for MVP

- Multi-tenancy, authentication, authorization, RBAC
- Webhook-based real-time ingestion (manual trigger via CLI is sufficient)
- Production availability, SLAs, redundancy
- Branch-aware indexing (main branch only)
- Cross-encoder self-hosting (use API-based or Azure semantic ranking)
- GPU infrastructure for self-hosted embedding models
- Code entity graph / SCIP integration
- CI/CD pipeline for the search platform itself
- Mobile or native client interfaces

---

## 13. Future Work (Post-MVP)

After the MVP validates retrieval quality, the following capabilities are prioritized for subsequent phases:

1. **Webhook-based ingestion**: Azure Event Grid + Service Bus for real-time push-to-searchable.
2. **Self-hosted embedding models**: TEI on Azure GPU VMs for air-gapped or cost-optimized deployments.
3. **Code entity graph**: SCIP or tree-sitter-based dependency graph for structural retrieval.
4. **Multi-tenancy and auth**: Tenant isolation, permission sync from GitHub/GitLab RBAC, pre-retrieval filtering.
5. **Production infrastructure**: Container Apps, autoscaling, monitoring, SLOs.
6. **Branch-aware indexing**: Copy-on-write overlays for non-default branches.
7. **LLM-powered query expansion**: Rewrite user queries for better retrieval before embedding.
