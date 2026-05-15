# Search & Retrieval Design

**Author:** Kane (Search / Retrieval Engineer)
**Date:** 2026-05-12
**Status:** Draft — pending team review
**PRD Reference:** [docs/prd-code-search-mvp.md](../prd-code-search-mvp.md)
**Architecture Reference:** [docs/plan/architecture.md](architecture.md)

---

## 1. Retrieval Pipeline Design

### 1.1 Query Flow

Every query — whether from the CLI, the API, or the eval harness — follows the same pipeline:

```
User Query (text)
    │
    ▼
┌────────────────┐
│ Query Processor │  ─── normalize, expand, extract filters
└───────┬────────┘
        │
        ▼
┌────────────────┐
│ Query Embedder  │  ─── embed query text with configured model
└───────┬────────┘
        │
        ├──────────────────────────┐
        ▼                          ▼
┌──────────────┐          ┌───────────────┐
│ BM25 Retrieval│          │Vector Retrieval│  ─── content_vector and/or summary_vector
│ (text search) │          │ (ANN search)   │
└───────┬──────┘          └───────┬───────┘
        │                          │
        └──────────┬───────────────┘
                   ▼
          ┌────────────────┐
          │  RRF Fusion     │  ─── merge ranked lists with reciprocal rank fusion
          └───────┬────────┘
                  ▼
          ┌────────────────┐
          │  Reranker       │  ─── rescore top-N candidates with cross-encoder or LLM
          └───────┬────────┘
                  ▼
          ┌────────────────┐
          │ Result Assembly │  ─── attach metadata, scores, source attribution
          └────────────────┘
```

### 1.2 Query Processor

The query processor is intentionally minimal for the MVP. Code search queries are typically short (3–8 tokens) and don't benefit from heavy NLP preprocessing. We do the following:

**Normalization:**
- Trim whitespace, collapse multiple spaces.
- Preserve case for code identifiers (no lowercasing). BM25 analyzers in Azure AI Search handle case normalization on the index side; our query text should arrive as the user typed it so vector embeddings capture intent accurately.
- Detect and strip leading filter syntax if we add it later (e.g., `lang:python validate_email`).

**Filter extraction:**
- If the query contains structured filter prefixes (`repo:`, `lang:`, `path:`), extract them into the filter parameter and pass the remaining text as the search query.
- Example: `lang:python validate email` → query=`validate email`, filter=`language eq 'python'`.
- This is Phase 3 work. For Phase 1–2, filters are passed explicitly via API parameters.

**What we're NOT doing (MVP):**
- Query expansion (synonym injection, acronym expansion). This is post-MVP — see PRD Section 13 on LLM-powered query expansion.
- Spell correction. Code search queries rarely benefit from it; identifier typos are better caught by vector similarity.
- Query classification (is this a conceptual vs. navigational query?). The eval harness tags queries by type, but the retrieval pipeline treats them uniformly.

### 1.3 Query Embedding

The query text is embedded using the same model that produced the index vectors. This is a hard constraint: the query embedding model and the index embedding model must match.

```python
def embed_query(query: str, embedder: EmbedderStrategy, config: dict) -> list[float]:
    """Embed a query string. Returns a single vector."""
    vectors = embedder.embed([query], config)
    return vectors[0]
```

For multi-vector strategies (`hybrid_rrf_summary`), we embed the query once and use the same vector for both `content_vector` and `summary_vector` similarity search. This works because the embedding model maps queries and documents into the same space — the summary was written in natural language, and user queries are also natural language, so the summary_vector search may actually have better alignment than the content_vector search for conceptual queries.

If we later find that queries need different embeddings for summary search vs. code search, we can introduce a separate query-side summarization step. But that's an experiment to run, not an assumption to build in.

### 1.4 BM25 Retrieval

BM25 retrieval uses Azure AI Search's full-text search capabilities.

**Searchable fields:** `content`, `summary`, `file_path`

**Why three fields:**
- `content`: matches keyword queries that reference exact identifiers, function names, class names, error messages.
- `summary`: matches natural language conceptual queries ("function that validates email") because the summary was written in English.
- `file_path`: matches navigational queries ("UserService.java", "utils/validation").

**Azure AI Search text query:**
```
search=<query text>
searchFields=content,summary,file_path
queryType=full
$top=<top_k>
$filter=<optional OData filter>
```

**Field weighting:** Azure AI Search supports field-level boosting via scoring profiles. Initial configuration:

| Field | Boost Weight | Rationale |
|-------|-------------|-----------|
| `content` | 1.0 | Baseline — direct code match |
| `summary` | 1.5 | NL summaries bridge the vocabulary gap; boost them for conceptual queries |
| `file_path` | 2.0 | Path matches are high-signal for navigational queries |

These weights are **initial hypotheses to validate in Phase 2 eval**, not tuned values. We picked them based on intuition about signal strength — path matches are high-confidence for navigational queries, summaries bridge the vocabulary gap for conceptual queries, content is the baseline.

**Planned experiment (Phase 2, comparison #10):** Sweep `file_path` weight across `{1.0, 1.5, 2.0, 3.0}` while holding `content=1.0` and `summary=1.5` fixed. Measure MRR and NDCG@10 per query type. If `file_path` weight matters, extend the sweep to `summary` weight. This is cheap to run — same index, different scoring profile at query time — so we should test rather than guess. On the SQLite backend, FTS5 `bm25()` column weights are set per query, making the sweep trivial.

**Scoring profile definition:**
```json
{
  "name": "code_search_profile",
  "text": {
    "weights": {
      "content": 1.0,
      "summary": 1.5,
      "file_path": 2.0
    }
  }
}
```

### 1.5 Vector Retrieval

Vector search uses Azure AI Search's native vector search capability (HNSW index).

**Two vector fields, two retrieval paths:**

| Vector Field | What It Captures | Best For |
|---|---|---|
| `content_vector` | Semantic meaning of the raw code | Queries that reference code patterns, structure, idioms |
| `summary_vector` | Semantic meaning of the NL summary | Conceptual queries ("function that validates email") |

**Azure AI Search vector query:**
```json
{
  "vectorQueries": [
    {
      "vector": [0.1, 0.2, ...],
      "fields": "content_vector",
      "kind": "vector",
      "k": 100
    }
  ]
}
```

For `hybrid_rrf_summary`, we issue two vector queries in the same request:
```json
{
  "vectorQueries": [
    {
      "vector": [0.1, 0.2, ...],
      "fields": "content_vector",
      "kind": "vector",
      "k": 100
    },
    {
      "vector": [0.1, 0.2, ...],
      "fields": "summary_vector",
      "kind": "vector",
      "k": 100
    }
  ]
}
```

Azure AI Search fuses multiple vector queries via RRF automatically when they appear in the same request. This is a significant architectural advantage — we get multi-vector fusion without implementing our own merge logic.

**HNSW parameters** (from architecture doc, confirmed by PRD):
- `m`: 4 (number of bi-directional links per node)
- `efConstruction`: 400 (search width during index build)
- `efSearch`: 500 (search width at query time)
- `metric`: cosine

These are reasonable defaults for code search at MVP scale. At <1M documents on a Basic tier, HNSW recall is not a bottleneck. We'll tune `efSearch` only if we see recall@100 underperforming expectations.

### 1.6 RRF Fusion Strategy

Reciprocal Rank Fusion combines ranked lists from different retrievers into a single ranking. The formula:

$$RRF(d) = \sum_{r \in R} \frac{1}{k + rank_r(d)}$$

Where:
- $d$ is a document
- $R$ is the set of ranked lists being fused
- $rank_r(d)$ is the rank of document $d$ in list $r$ (1-based)
- $k$ is a constant that dampens the influence of high-ranked results

**Why RRF and not linear combination:**
- RRF is rank-based, not score-based. BM25 scores and cosine similarity scores are on different scales and distributions. Normalizing them for weighted combination is fragile and dataset-dependent. RRF sidesteps this entirely.
- Azure AI Search implements RRF natively for hybrid queries. We get it for free.
- The IR literature shows RRF is competitive with learned fusion on most benchmarks, and it requires zero training data.

**k parameter:**

The default is $k = 60$ (Azure AI Search's default, also the value from the original Cormack et al. paper).

What $k$ controls:
- **Low $k$ (e.g., 1–10):** Top-ranked results dominate. If both BM25 and vector agree on #1, it wins by a huge margin.
- **High $k$ (e.g., 60–100):** Scores are more compressed. Results that appear in multiple lists get a boost, but the magnitude difference between ranks is smaller. This is more democratic — a result at position 5 in both lists may outscore a result at position 1 in one list.

**Plan:** Start with $k=60$. Run eval. Then test $k \in \{10, 20, 30, 40, 60, 80, 100\}$ and measure MRR/NDCG@10 across the eval dataset. I expect the sensitivity to be low (maybe 0.01–0.03 MRR difference), but we should confirm.

**Two-way vs. three-way RRF:**

| Strategy | Lists Fused | When to Use |
|---|---|---|
| `hybrid_rrf` | BM25 + content_vector | Default. Simpler, faster. |
| `hybrid_rrf_summary` | BM25 + content_vector + summary_vector | Tests whether summary embeddings add value. Three lists = more recall but potentially noisier. |

The three-way fusion gives each list equal weight. If summary_vector is noisy, it dilutes the signal from the other two. We'll measure this directly: run `hybrid_rrf` and `hybrid_rrf_summary` on the eval dataset and compare MRR/NDCG@10. If summary_vector doesn't help, we drop it and save the index space and embedding cost.

### 1.7 Reranking Stage

Reranking rescores the top-N candidates from retrieval to improve precision in the final top-K. This is a second-stage operation: retrieval casts a wide net (100 candidates), reranking picks the best 10.

**Strategy comparison:**

| Strategy | Latency | Quality | Cost | When to Use |
|---|---|---|---|---|
| `passthrough` | 0ms | Baseline | Free | Baseline measurement |
| `azure_semantic` | ~50ms | Good | Included in AI Search pricing | Simplest to deploy, no extra infra |
| `cross_encoder` | ~100–200ms | Better | API call or self-hosted | Default for quality-sensitive experiments |
| `llm_rerank` | ~1–3s | Best (maybe) | $$$ per query | When we need maximum quality and can tolerate latency |

**Cross-encoder design:**

The cross-encoder scores each `(query, chunk_text)` pair independently. The scores are not comparable across queries, but they are comparable within a query, which is all we need for reranking.

```python
def cross_encoder_rerank(
    query: str,
    candidates: list[ScoredChunk],
    model: str,
    endpoint: str,
    top_n_input: int = 50,
    top_k_output: int = 10,
) -> list[ScoredChunk]:
    """Rerank top_n_input candidates, return top_k_output."""
    # Take only top_n_input candidates to limit cost
    to_rerank = candidates[:top_n_input]

    # Score each (query, chunk) pair
    pairs = [(query, c.chunk.content) for c in to_rerank]
    scores = score_pairs(pairs, model, endpoint)

    # Re-sort by cross-encoder score
    for candidate, score in zip(to_rerank, scores):
        candidate.rerank_score = score
        candidate.source += "+rerank"

    reranked = sorted(to_rerank, key=lambda c: c.rerank_score, reverse=True)
    return reranked[:top_k_output]
```

**Default model:** `cross-encoder/ms-marco-MiniLM-L-6-v2` — this is the standard benchmark reranker. It's trained on MS MARCO (web search), not code, so there's a domain mismatch. However, it scores the natural language summary text well, and the IR community consistently finds that even out-of-domain cross-encoders improve NDCG by 5–15%.

**Future consideration:** Fine-tune a cross-encoder on code search relevance judgments from our eval dataset. This is post-MVP but would be the highest-impact quality improvement.

**Azure semantic ranking:**

Azure AI Search has a built-in semantic ranker. It uses Microsoft's reading comprehension models to rerank results. We can enable it with a single config flag — no infrastructure to manage.

```json
{
  "queryType": "semantic",
  "semanticConfiguration": "code-search-semantic",
  "captions": "extractive",
  "answers": "extractive"
}
```

Pros: zero operational overhead, extractive captions are useful for the UI.
Cons: black box, can't tune it, requires Standard tier (not Free/Basic).

**Implementation order:** `passthrough` (Week 2) → `cross_encoder` (Week 5) → `azure_semantic` (Week 5) → `llm_rerank` (post-MVP or if cross-encoder disappoints).

### 1.8 Result Assembly

After retrieval and reranking, results are assembled into a structured response:

```python
@dataclass
class SearchResult:
    chunk_id: str
    repo_id: str
    file_path: str
    language: str
    content: str
    summary: str | None
    start_line: int
    end_line: int
    parent_scope: str | None
    
    # Scoring breakdown
    retrieval_score: float       # score from the retriever (BM25, vector, or RRF)
    rerank_score: float | None   # score from the reranker, if applied
    final_score: float           # score used for final ordering
    
    # Attribution
    retrieval_source: str        # which retriever(s) contributed: "bm25", "vector", "bm25+vector", etc.
    reranker_used: str           # which reranker was applied: "passthrough", "cross_encoder", etc.
    
    # Latency breakdown
    embed_latency_ms: float
    retrieve_latency_ms: float
    rerank_latency_ms: float
    total_latency_ms: float
```

Every result carries its full provenance: which retriever found it, what scores it got at each stage, and how long each stage took. This is essential for the eval harness and for debugging retrieval quality issues.

---

## 2. Hybrid Search Architecture — Azure AI Search

### 2.1 How Azure AI Search Handles Hybrid Queries

Azure AI Search natively supports hybrid queries that combine text search (BM25) and vector search in a single API call. This is a critical architectural decision — we're not building RRF ourselves for the primary hybrid strategy.

A single hybrid request:

```json
{
  "search": "function that validates email addresses",
  "searchFields": "content,summary,file_path",
  "scoringProfile": "code_search_profile",
  "vectorQueries": [
    {
      "vector": [0.1, 0.2, ...],
      "fields": "content_vector",
      "kind": "vector",
      "k": 100
    }
  ],
  "filter": "repo_id eq 'flask' and language eq 'python'",
  "top": 100,
  "select": "id,repo_id,file_path,language,content,summary,start_line,end_line,parent_scope,node_type"
}
```

Azure AI Search internally:
1. Runs BM25 over `content`, `summary`, `file_path` with the specified scoring profile.
2. Runs HNSW vector search over `content_vector`.
3. Fuses the two result lists via RRF with $k=60$.
4. Returns the top-N fused results.

This happens in a single round-trip. No client-side merge required.

### 2.2 Multi-Field Search Design

**BM25 searchable fields and their analyzers:**

| Field | Analyzer | Rationale |
|---|---|---|
| `content` | `standard.lucene` (default) | Code content needs standard tokenization — splits on whitespace and punctuation, which handles most identifier styles (snake_case, camelCase via subword splitting) |
| `summary` | `en.lucene` | English language analyzer with stemming. Summaries are English text, so stemming helps ("validates" matches "validation") |
| `file_path` | Custom: path analyzer | File paths need special tokenization: split on `/`, `.`, `-`, `_` so searching "validation" matches "src/utils/validation.py" |

**Custom path analyzer definition:**
```json
{
  "name": "path_analyzer",
  "tokenizer": "path_hierarchy_v2",
  "tokenFilters": ["lowercase"]
}
```

The `path_hierarchy_v2` tokenizer splits "src/utils/validation.py" into tokens: `src`, `src/utils`, `src/utils/validation.py`. This lets prefix path queries work naturally.

### 2.3 Filter Integration

Azure AI Search supports OData filters that are applied pre-retrieval (before BM25/vector scoring). This is critical for performance — filters narrow the candidate set before the expensive scoring operation.

**Filterable fields and their use:**

| Filter | OData Syntax | Use Case |
|---|---|---|
| Repository | `repo_id eq 'flask'` | Search within a single repo |
| Language | `language eq 'python'` | Restrict to one language |
| Path prefix | `search.ismatch('src/utils/*', 'file_path')` | Search within a directory |
| Node type | `node_type eq 'function_definition'` | Find only functions |
| Embedding model | `embedding_model eq 'voyage_3_5'` | Filter to specific model's embeddings during migration |

**Pre-filter vs. post-filter:** Azure AI Search applies filters before vector search (pre-filtering). This means filtered vector queries may return fewer than $k$ results if the filtered set is small. This is acceptable for MVP — our repos are large enough that language+repo filters won't starve the vector search.

### 2.4 RRF Parameter Selection

**Default: $k=60$**

This is Azure AI Search's built-in value and the Cormack et al. recommendation. We cannot change it for the native hybrid query — Azure AI Search uses $k=60$ internally and does not expose the parameter.

**When we control $k$:** For strategies where we fuse results client-side (e.g., `multi_vector_rrf` where we merge results from multiple embedding models), we implement RRF ourselves and can tune $k$.

**Tuning plan:**
1. Phase 1–2: use Azure's native hybrid RRF ($k=60$, not tunable).
2. Phase 2–3: for client-side RRF (multi-model fusion), test $k \in \{10, 20, 30, 60, 100\}$.
3. If we find $k$ matters, test the full range $\{1, 5, 10, 20, 30, 40, 50, 60, 80, 100\}$.
4. Report MRR/NDCG@10 per $k$ value and choose the winner.

I expect $k$ sensitivity to be low. The original paper showed minimal variance for $k \in [40, 80]$. But this is a cheap experiment to run — just re-scoring cached results — so we should confirm.

---

## 3. Evaluation Harness Design

The eval harness is how we know if we're making progress. It's the most important thing I build.

### 3.1 Evaluation Dataset Structure

```json
{
  "version": "1.0",
  "created_at": "2026-05-12T00:00:00Z",
  "queries": [
    {
      "query_id": "q001",
      "query": "function that validates email addresses",
      "query_type": "conceptual",
      "repo_id": "flask",
      "expected_results": [
        {
          "chunk_id": "abc123",
          "file_path": "src/utils/validation.py",
          "function_name": "validate_email",
          "start_line": 42,
          "end_line": 67,
          "relevance": 3
        },
        {
          "chunk_id": "def456",
          "file_path": "tests/test_validation.py",
          "function_name": "test_validate_email",
          "start_line": 10,
          "end_line": 25,
          "relevance": 1
        }
      ]
    }
  ]
}
```

**Relevance scale (graded):**

| Score | Label | Meaning |
|-------|-------|---------|
| 3 | Highly relevant | This IS the answer. The chunk directly and completely satisfies the query. |
| 2 | Relevant | This chunk is useful and related. A developer would reference it. |
| 1 | Marginal | Tangentially related. Contains relevant keywords but doesn't satisfy the query. |
| 0 | Irrelevant | Not useful for this query. |

Graded relevance matters for NDCG. Binary relevance (relevant/not) would hide the distinction between "great result at position 1" and "okay result at position 1."

### 3.2 Query Type Taxonomy

Three query types, matching the PRD's specification. Each type stress-tests different parts of the retrieval pipeline.

| Type | Description | Example | What It Tests |
|------|-------------|---------|---------------|
| **Conceptual** | "What does X do?" or "How is Y implemented?" | "function that validates email addresses" | Vector search quality, summary embeddings, NL understanding |
| **Navigational** | "Find file/class/function X" | "UserService.java" or "def parse_config" | BM25 on identifiers, file_path search, exact match |
| **Dependency** | "What uses X?" or "Where is X imported?" | "files that import Flask" or "callers of validate_email" | Chunk metadata (imports field), BM25 on import statements |

**Distribution target in the eval dataset:**
- Conceptual: 40–50% — this is where hybrid search should shine vs. keyword-only.
- Navigational: 30–35% — BM25's strength; vector should at least not hurt.
- Dependency: 15–25% — hardest for the MVP (no code graph). Tests edge cases.

This distribution reflects real developer search patterns: most searches are either "what does this do" or "where is this thing."

### 3.3 Metrics

All metrics are computed per eval run and stored in the metadata DB.

**Primary metrics:**

| Metric | Definition | Target | Why |
|--------|-----------|--------|-----|
| **MRR** | Mean Reciprocal Rank — average of 1/rank of the first relevant result | ≥ 0.7 | The PRD's primary metric. MRR 0.7 means the first relevant result is at position 1–2 on average. |
| **NDCG@10** | Normalized Discounted Cumulative Gain at cutoff 10 | ≥ 0.6 | Measures ranking quality with graded relevance. Are highly relevant results ranked above marginal ones? |

**Secondary metrics:**

| Metric | Definition | Why |
|--------|-----------|-----|
| **NDCG@5** | NDCG at tighter cutoff | Are the top-5 results good? Developers rarely look past page 1. |
| **Recall@10** | Fraction of relevant results in top 10 | Did the developer see it without scrolling? |
| **Recall@100** | Fraction of relevant results in top 100 | Retrieval ceiling. If recall@100 is low, no reranker can save us. |
| **Precision@10** | Fraction of top 10 that are relevant | Are we showing junk? |

**Operational metrics (per query):**

| Metric | Why |
|--------|-----|
| Latency p50, p95, p99 | User experience. Target p95 < 500ms for retrieve+rerank. |
| Embed latency | How long to embed the query vector. |
| Retrieve latency | BM25 + vector + RRF time (Azure AI Search round-trip). |
| Rerank latency | Cross-encoder or LLM rerank time. |

**Per-query-type breakdown:** All primary and secondary metrics are reported both in aggregate and per query type (conceptual, navigational, dependency). This tells us which query types benefit most from hybrid search and where to focus tuning.

### 3.4 Metric Computation

```python
def mrr(results: list[EvalQueryResult]) -> float:
    """Mean Reciprocal Rank across all queries."""
    reciprocal_ranks = []
    for r in results:
        # Find the rank of the first relevant result (relevance >= 2)
        for i, result in enumerate(r.ranked_results):
            if result.relevance >= 2:
                reciprocal_ranks.append(1.0 / (i + 1))
                break
        else:
            reciprocal_ranks.append(0.0)
    return sum(reciprocal_ranks) / len(reciprocal_ranks)


def ndcg_at_k(results: list[EvalQueryResult], k: int) -> float:
    """Normalized Discounted Cumulative Gain at cutoff k."""
    ndcg_scores = []
    for r in results:
        # DCG of the actual ranking
        dcg = sum(
            r.ranked_results[i].relevance / math.log2(i + 2)
            for i in range(min(k, len(r.ranked_results)))
        )
        # Ideal DCG: sort by relevance descending
        ideal_rels = sorted(
            [er.relevance for er in r.expected_results], reverse=True
        )
        idcg = sum(
            ideal_rels[i] / math.log2(i + 2)
            for i in range(min(k, len(ideal_rels)))
        )
        ndcg_scores.append(dcg / idcg if idcg > 0 else 0.0)
    return sum(ndcg_scores) / len(ndcg_scores)
```

**Relevance threshold for MRR:** A result is "relevant" for MRR purposes if its relevance score is ≥ 2. Marginal results (relevance=1) are not counted as "found" for MRR — we don't want to reward the system for surfacing tangentially related code.

### 3.5 A/B Comparison Methodology

Every experiment follows the same structure:

1. **Define the variable:** exactly one thing changes between config A and config B.
2. **Run both configs** against the same eval dataset version.
3. **Produce a delta report:**

```
Comparison: config_A vs config_B
Variable changed: retriever.strategy (bm25_only → hybrid_rrf)
Dataset: v1.0 (142 queries)

                  config_A    config_B    Delta     Significant?
MRR               0.52        0.71        +0.19     Yes (p<0.01)
NDCG@10           0.45        0.63        +0.18     Yes (p<0.01)
NDCG@5            0.40        0.58        +0.18     Yes (p<0.01)
Recall@10         0.38        0.55        +0.17     Yes (p<0.01)
Recall@100        0.72        0.84        +0.12     Yes (p<0.05)
Precision@10      0.31        0.44        +0.13     Yes (p<0.01)
Latency p50       45ms        62ms        +17ms
Latency p95       120ms       180ms       +60ms

Per query type:
  Conceptual:     MRR +0.28   NDCG@10 +0.25
  Navigational:   MRR +0.08   NDCG@10 +0.09
  Dependency:     MRR +0.15   NDCG@10 +0.14

Queries where B wins (top 5 by MRR delta):
  q042: "authentication middleware" — A: rank 8, B: rank 1
  q017: "rate limiting implementation" — A: not found, B: rank 3
  ...

Queries where A wins (top 5 by MRR delta):
  q091: "def parse_args" — A: rank 1, B: rank 2
  ...
```

**Statistical significance:** Use a paired bootstrap test (1000 resamples) over per-query MRR scores. With 100+ queries, we have enough data for meaningful significance tests. Report p-values. Don't celebrate a +0.02 MRR improvement unless it's significant.

**Configuration snapshot:** Both config files are stored with the eval run. Reproducibility is non-negotiable.

### 3.6 Bootstrapping the Initial Eval Dataset

This is the chicken-and-egg problem: we need an eval dataset to measure quality, but we need some retrieval capability to build the dataset efficiently. The eval dataset is the highest-risk dependency on the roadmap — everything gates on it. Here's the concrete plan.

#### 3.6.1 Target Repos for Eval

We index 1–3 well-known open source repos with diverse code patterns. Selection criteria: popular enough that the team knows them, varied in structure (web framework, HTTP library, CLI tool), Python-first since our chunker and analyzers start there.

| Repo | Why | Diversity |
|------|-----|-----------|
| **pallets/flask** | Well-structured web framework. Clear module boundaries, decorators, middleware patterns, session handling. Rich README and issue history for query inspiration. | OOP + decorators, medium codebase |
| **psf/requests** | Clean HTTP library. Small enough to know thoroughly, widely imported, good dependency query targets. | Functional style, adapter pattern, small codebase |
| **pallets/click** | CLI framework. Different domain from web — tests generalization. Decorators, parameter types, help text generation. | Decorator-heavy, nested groups, medium codebase |

Flask is the primary eval repo (indexed first, most queries). Requests and Click add breadth. All three are pure Python, well-documented, and have extensive issue/discussion history to mine for realistic queries.

#### 3.6.2 Query Generation Approach

We generate ~100 queries using two complementary methods, ensuring neither method biases the dataset toward keyword-friendly or embedding-friendly queries.

**Method 1: Manual curation (~40 queries)**

Mine queries from real developer information needs:
- **From READMEs and tutorials:** Read the Flask tutorial, note questions a developer would ask while following it. E.g., "how does Flask handle request context" from the Application Context docs.
- **From GitHub issues:** Scan recent issues for questions developers actually asked. E.g., issue "How do I access the request body?" → query "access request body in Flask."
- **From common developer tasks:** Think about what a new contributor would search for: "error handling middleware," "how to register a blueprint," "database connection teardown."
- **Navigational from code exploration:** Browse the repo, pick functions/classes, write how a developer would search for them without knowing the exact name.

**Method 2: LLM-assisted generation (~40 queries)**

Feed an LLM sample code chunks and ask it to generate realistic search queries:

```
Given this code chunk from Flask's sessions.py:

class SecureCookieSessionInterface(SessionInterface):
    def open_session(self, app, request):
        s = self.get_signing_serializer(app)
        ...

Generate 3 realistic search queries a developer might use to find this code:
1. A conceptual query (what does it do?)
2. A navigational query (find this specific thing)
3. A dependency query (what uses/imports this?)
```

This scales well — run it over 30–40 diverse chunks and curate the output. Discard queries that are too specific to the chunk text (those are just keyword extraction, not realistic queries) or too vague to have a clear relevant result.

**Remaining ~20 queries:** Fill gaps in category coverage after the first 80 queries are written. Check the distribution and add queries to underrepresented categories.

**Category coverage targets:**

| Category | Target Count | Target % |
|----------|-------------|----------|
| Conceptual | 40–50 | 40–50% |
| Navigational | 30–35 | 30–35% |
| Dependency | 15–25 | 15–25% |

#### 3.6.3 Relevance Grading Process

**Who grades:**
- The person who writes a query does NOT grade it — they're biased toward their own mental model of the answer.
- At least **2 graders per query**. For the initial dataset, Kane + one other team member (Drew or another engineer familiar with the repos).
- Grading scale is the same 0–3 defined in Section 3.1.

**Grading workflow:**
1. Grader receives: query text, query category, repo name, and the full list of indexed chunks for that repo.
2. Grader searches the codebase (using grep, IDE search, or manual browsing — NOT the search system, to avoid circular bias).
3. For each chunk they find relevant, assign a relevance score (0–3).
4. Record in the dataset with attribution.

**Resolving disagreements:**
- If two graders disagree by 1 point (e.g., one says 2, other says 3), take the average rounded down. This is conservative — we'd rather undercount relevance than overcount.
- If graders disagree by 2+ points (e.g., one says 1, other says 3), they discuss and resolve. If still no agreement, a third grader breaks the tie.
- Track disagreement rate. If it exceeds 20% of queries, the grading guidelines need clarification.

#### 3.6.4 Dataset Schema

Each record in `eval/dataset.json` follows this schema:

```json
{
  "query_id": "q001",
  "query_text": "how does Flask deserialize session data from cookies",
  "category": "conceptual",
  "repo_id": "flask",
  "judgments": [
    {
      "chunk_id": "flask-sessions-opencookie-abc123",
      "relevance_score": 3,
      "grader": "kane",
      "notes": "Direct implementation of session deserialization"
    },
    {
      "chunk_id": "flask-sessions-interface-def456",
      "relevance_score": 2,
      "grader": "drew",
      "notes": "Base class interface, relevant context"
    }
  ]
}
```

**Required fields per query:** `query_id`, `query_text`, `category` (conceptual|navigational|dependency), `repo_id`.
**Required fields per judgment:** `chunk_id`, `relevance_score` (0–3), `grader`, `notes` (brief rationale — keeps graders honest and helps debug disagreements later).

#### 3.6.5 Bootstrap Timeline

| Milestone | When | What |
|-----------|------|------|
| Target repos selected, cloned, explored | Week 1 Day 1–2 | Flask + Requests minimum |
| 50 queries drafted (manual + LLM) | Week 1 Day 3–4 | Enough to start baseline eval runs |
| 50 queries graded (2 graders each) | Week 1 Day 5 | Minimum viable eval dataset |
| 100+ queries drafted and graded | End of Week 2 | Full Phase 1 eval dataset |
| Dataset grows via query UI feedback | Weeks 6–8 | Virtuous cycle: usage → judgments → better eval |
| Adversarial expansion | Week 8 | Target failure modes from eval runs |

The 50-query milestone at end of Week 1 is the hard gate. Below that, metric variance is too high for meaningful A/B comparison. 100+ queries by Week 2 is the target for Phase 1 strategy comparisons.

**Phase 2: Expand via the query UI (Weeks 6–8)**

Once the query interface is running with relevance feedback (Ash + Lambert), use it to:
1. Run exploratory queries.
2. Mark results as relevant/irrelevant.
3. Export judgments to the eval dataset.

This creates a virtuous cycle: better search → more usage → more judgments → better eval → better search.

**Phase 3: Adversarial expansion (Week 8)**

Specifically target queries where the system performs poorly:
1. Run eval, find queries with MRR = 0 (no relevant result in top 10).
2. Analyze why: is the chunk not in the index? Is the embedding bad? Is BM25 needed?
3. Write more queries that probe the same failure mode.
4. Re-run eval to measure whether fixes generalize.

### 3.7 Relevance Judgment Collection Workflow

**Who judges:** Primarily me (Kane) for the initial dataset. The query UI enables any team member to contribute. Drew may also contribute domain expertise.

**Judgment interface (in the query UI):**
- For each result, show: file path, code snippet (syntax highlighted), summary (if available), and the retrieval source.
- Three-click relevance rating: irrelevant (0), marginal (1), relevant (2), highly relevant (3).
- Each judgment is stored in the `eval_judgments` table with `judged_by` attribution.
- Periodically export judgments to `eval/dataset.json`.

**Inter-annotator agreement:** With one primary judge (me), we don't need formal IAA metrics. But if multiple team members judge, we should check agreement on a shared subset. Simple percent agreement is sufficient for the MVP — kappa or alpha are overkill at 100 queries.

### 3.8 Query Latency Observability

We don't have a latency budget yet — no one has defined what "fast enough" means for this system. But we need the instrumentation in place now so we have baseline data when that conversation happens.

#### 3.8.1 Latency Breakdown Fields

Every query result (from the eval harness, CLI, or API) must report these timing fields:

| Field | What It Measures |
|-------|------------------|
| `embed_ms` | Time to embed the query text into a vector (embedding API call) |
| `retrieve_ms` | Time for BM25 + vector retrieval + RRF fusion (Azure round-trip or SQLite queries) |
| `rerank_ms` | Time for reranking stage (0 if `passthrough`) |
| `total_ms` | Wall-clock end-to-end from query receipt to result assembly |

These are already defined in the `SearchResult` dataclass (Section 1.8). The requirement here is that they are **always populated, never null** — even in eval runs where we're focused on quality metrics. Latency data collected during eval runs is free instrumentation.

#### 3.8.2 Baseline Capture

During Phase 1–2 eval runs, we log latency percentiles per strategy combination in `eval_runs` metadata:

```json
{
  "run_id": "eval-run-042",
  "strategy": "sqlite_hybrid_rrf + cross_encoder",
  "latency": {
    "embed_ms":    { "p50": 12, "p95": 28, "p99": 45 },
    "retrieve_ms": { "p50": 6,  "p95": 15, "p99": 22 },
    "rerank_ms":   { "p50": 180, "p95": 310, "p99": 420 },
    "total_ms":    { "p50": 205, "p95": 360, "p99": 490 }
  }
}
```

This gives us a latency profile per strategy combo. When Drew or the team sets a latency target, we can immediately check which strategies meet it.

#### 3.8.3 Expected Ranges (Estimates, Not Targets)

These are rough estimates for reference based on component characteristics. They are **not** performance targets — we have no latency budget yet.

| Strategy | Expected `total_ms` Range | Dominant Cost |
|----------|--------------------------|---------------|
| `passthrough` (no rerank) | ~50–150ms | Embedding API + retrieval round-trip |
| `cross_encoder` | ~200–500ms | Reranking 50 pairs through the cross-encoder |
| `azure_semantic` | ~150–400ms | Azure's built-in semantic ranker |
| `llm_rerank` (post-MVP) | ~1–3s | LLM API call for reranking |

SQLite backend will be significantly faster on `retrieve_ms` (sub-10ms vs. 50–200ms for Azure), but `embed_ms` and `rerank_ms` are the same since they hit the same external APIs.

#### 3.8.4 What We Do With This Data

For now: collect and store. The baseline data will inform future decisions about:
- Whether reranking is acceptable for interactive use or should be async/optional.
- Whether embedding latency justifies caching query embeddings for repeated/similar queries.
- What tier of Azure AI Search (and which region) meets latency requirements at scale.

No premature optimization — measure first, then decide.

---

## 4. Shadow Indexing for A/B Comparison

Shadow indexing lets us run two pipeline configurations against the same data simultaneously, enabling direct A/B comparison without reindexing.

### 4.1 Architecture

```
                   ┌─────────────────────────┐
                   │    Same source data      │
                   │  (repos, chunks, files)  │
                   └─────────┬───────────────┘
                             │
               ┌─────────────┴─────────────┐
               ▼                             ▼
    ┌─────────────────────┐     ┌─────────────────────┐
    │  Index A (primary)   │     │  Index B (shadow)    │
    │  code-search-exp-01  │     │  code-search-exp-02  │
    │  Voyage 3.5 vectors  │     │  OpenAI v3-large     │
    │  With summaries      │     │  Without summaries   │
    └──────────┬──────────┘     └──────────┬──────────┘
               │                             │
               ▼                             ▼
    ┌─────────────────────┐     ┌─────────────────────┐
    │  Retriever A config  │     │  Retriever B config  │
    └──────────┬──────────┘     └──────────┬──────────┘
               │                             │
               └─────────────┬───────────────┘
                             ▼
                   ┌─────────────────────┐
                   │  Eval Harness       │
                   │  (runs both, diffs) │
                   └─────────────────────┘
```

### 4.2 Implementation

**Approach: separate Azure AI Search indexes.**

Each experiment gets its own index within the same Azure AI Search service. The Free tier supports 3 indexes; Basic supports 15. This is sufficient for MVP experimentation.

**Index naming convention:** `code-search-{experiment-name}` (e.g., `code-search-voyage35-treesitter`, `code-search-openai-fixedsize`).

**Workflow:**
1. Create config A with `index_name: code-search-exp-A`.
2. Create config B with `index_name: code-search-exp-B` (and whatever variable changed).
3. Run `codesearch index --config config-A.yaml`.
4. Run `codesearch index --config config-B.yaml`.
5. Run `codesearch eval --config config-A.yaml` → results A.
6. Run `codesearch eval --config config-B.yaml --compare <run_A_id>` → delta report.

**Cost consideration:** Each additional index costs storage but not compute. On Basic tier (2GB), we can fit 5–10 experiment indexes for 5 repos. If we hit the storage limit, delete old experiment indexes.

**What shadow indexing does NOT do:** It doesn't serve both indexes simultaneously to end users. This isn't production A/B testing with traffic splitting. It's offline comparison via the eval harness. The query UI's side-by-side comparison feature (Phase 3) lets a human visually compare, but that's still explicit, not automated.

### 4.3 When to Use Shadow Indexing vs. Same-Index Comparison

| Scenario | Approach | Why |
|---|---|---|
| Different embedding models | Shadow index | Different vector dimensions/spaces, can't mix in one index |
| Different chunking strategies | Shadow index | Different chunks = different documents |
| Different retrieval strategies | Same index | Same data, different query-time behavior |
| Different rankers | Same index | Same retrieval, different post-processing |
| Different RRF k values | Same index | Same retrieval, different fusion |
| With vs. without summaries | Shadow index | Different summary_vector field population |

**Rule of thumb:** If the index content changes, use a shadow index. If only query-time behavior changes, use the same index.

---

## 5. Strategy Comparison Plan

This is the order in which we test retrieval strategies, designed to build understanding incrementally. Each comparison answers a specific question.

### 5.1 Phase 1 Comparisons (Weeks 1–2): Baselines

| # | Comparison | Question | Configs |
|---|-----------|----------|---------|
| 1 | `bm25_only` vs. `vector_only` | How does keyword search compare to semantic search on code? | Same index, different retrieval strategies |
| 2 | First MRR/NDCG@10 numbers | What's our starting point? | Record baselines for both |

**Expected outcome:** BM25 wins on navigational queries, vector wins on conceptual queries. If BM25 wins on everything, our embeddings are bad.

### 5.2 Phase 2 Comparisons (Weeks 3–5): Hybrid & Components

| # | Comparison | Question | Method |
|---|-----------|----------|--------|
| 3 | `hybrid_rrf` vs. best single method | Does hybrid beat both BM25 and vector alone? | Same index, different strategy |
| 4 | `hybrid_rrf` vs. `hybrid_rrf_summary` | Do summary embeddings help? | Shadow index (with/without summaries) |
| 5 | OpenAI v3-small vs. Voyage 3.5 | Which embedding model gives better retrieval? | Shadow index (different models) |
| 6 | `passthrough` vs. `cross_encoder` | Does reranking improve top-10 quality? | Same index, different ranker |
| 7 | `passthrough` vs. `azure_semantic` | Is Azure's built-in reranker sufficient? | Same index, different ranker |
| 8 | `cross_encoder` vs. `azure_semantic` | Which reranker is better for code? | Same index, different ranker |

**Expected outcome:** Hybrid beats both baselines (PRD Success Criterion #5). Summary embeddings help for conceptual queries. Reranking lifts NDCG@10 by 5–15%.

### 5.5 Summary Quality Validation Plan

LLM-generated summaries are a core enrichment in the pipeline — they power the `summary` BM25 field and `summary_vector` embeddings. But we're assuming they help retrieval. We need to verify.

**Indirect measure (Phase 2, comparison #4):** Compare `hybrid_rrf` (BM25 + content_vector) against `hybrid_rrf_summary` (BM25 + content_vector + summary_vector) on the eval dataset. If summaries improve retrieval, NDCG@10 delta is positive. This is the primary signal and it comes from an experiment we're already running — no extra work.

**Direct measure (Phase 2, stretch):** Sample 50 summaries from the indexed corpus. Have 2 team members rate each summary on a 1–5 scale for accuracy (does it correctly describe the code?) and relevance (would it help a developer find this code via search?). This catches the case where summaries are well-embedded but factually wrong — vector search wouldn't know the difference, but a human reviewer would. If we're tight on time, skip this and rely on the indirect measure.

**If summaries hurt retrieval (negative NDCG@10 delta):** Don't just disable them. Investigate which summary types degrade quality — it might be that summaries for short utility functions are noisy while summaries for complex classes are valuable. Check summary quality by `node_type` and by code length. The fix might be "only summarize chunks above N tokens" rather than "disable summaries entirely."

### 5.3 Phase 3 Comparisons (Weeks 6–8): Optimization

| # | Comparison | Question | Method |
|---|-----------|----------|--------|
| 9 | RRF $k$ sweep ($k \in \{10, 20, 30, 60, 100\}$) | Does $k$ matter? | Same index, client-side RRF |
| 10 | BM25 field weight sweep | Do scoring profile weights affect MRR? | Same index, different scoring profiles |
| 11 | tree-sitter function vs. fixed-size chunking | Does chunking strategy affect retrieval? | Shadow index (different chunks) |
| 12 | Winning config end-to-end | What's our best MRR/NDCG@10? | Final config on all repos |

**Expected outcome:** We have a data-backed winning configuration and a clear understanding of which components contribute most to quality.

### 5.4 Priority Order Rationale

Why this order:
1. **Baselines first.** You can't improve what you haven't measured.
2. **Hybrid before components.** Proving hybrid > either alone (PRD Success Criterion #5) is the highest-priority result.
3. **Embedding model before reranking.** Embedding choice has the largest impact on recall@100 — the retrieval ceiling that reranking can't fix. Get this right first.
4. **Reranking after retrieval is solid.** Reranking can only reorder what retrieval surfaces. If recall@100 is low, reranking is lipstick on a pig.
5. **Chunking last.** Chunking is Parker's domain, and chunking experiments require full reindexing. Do these after the retrieval pipeline is stable.

---

## 6. Dependencies

### 6.1 What I Need from Parker (Data / ML Pipeline)

| Dependency | When | Details |
|---|---|---|
| **Index schema implementation** | Week 1 | Parker implements the IndexWriter to the schema in architecture.md section 3.5. I need the index to exist with searchable fields and vector fields so I can query it. |
| **First indexed repo** | End of Week 1 | At least one repo (Flask or Requests) fully indexed with chunks + embeddings. I can't build or test retrievers without data. |
| **Embedding model choice** | Week 2 | Parker's embedding research doc will recommend a starting model. I need to know the model ID and dimensions to configure query-time embedding. |
| **Summary embeddings** | Week 3 | When the summarizer is working, Parker populates `summary_vector`. I need this to test `hybrid_rrf_summary` and `vector_summary` strategies. |
| **Second embedding model indexed** | Week 4 | Shadow index with a different embedding model so I can run comparison #5. |
| **Chunking strategy variants** | Week 5+ | Shadow indexes with different chunking strategies for comparison #11. |

**Contract:** Parker writes documents to the index; I read them via retrieval queries. The index schema (architecture.md section 3.5) is our shared contract. Any schema changes require coordination.

### 6.2 What I Need from Brett (Infra / Platform)

| Dependency | When | Details |
|---|---|---|
| **Azure AI Search instance** | Week 0 (Step 0) | Deployed and accessible. I need the service endpoint and an API key (query key for reads, admin key for index management). |
| **Azure AI Search tier decision** | Week 0 | Free tier (3 indexes, 50MB) is sufficient for Phase 1 but limits shadow indexing. Basic tier ($75/mo, 15 indexes, 2GB) is better for experimentation. I recommend Basic. |
| **Semantic ranker availability** | Week 5 | Azure semantic ranking requires Standard tier. If we want to test `azure_semantic`, Brett needs to provision Standard tier — or we skip this comparison. |
| **PostgreSQL tables** | Week 1 | The `eval_runs` and `eval_judgments` tables need to exist for the eval harness to store results. Lambert is handling migration, but Brett's PostgreSQL must be up. |

### 6.3 What I Need from Lambert (Backend / API)

| Dependency | When | Details |
|---|---|---|
| **`/search` API endpoint** | Week 6 | Lambert wraps my retriever + ranker pipeline in a FastAPI endpoint. I provide the callable; Lambert handles HTTP, validation, serialization. |
| **Relevance feedback API** | Week 6 | An endpoint that writes judgments to `eval_judgments`. I define the schema; Lambert implements the endpoint. |

### 6.4 What I Provide to the Team

| Output | Consumer | When |
|---|---|---|
| **Eval dataset** (`eval/dataset.json`) | All (primarily me, but validates everyone's work) | Week 1 |
| **BM25 retriever** | Lambert (API), eval harness | Week 2 |
| **Vector retriever** | Lambert (API), eval harness | Week 2 |
| **Hybrid RRF retriever** | Lambert (API), eval harness | Week 3 |
| **Eval harness with MRR/NDCG** | All (quality gate for every experiment) | Week 2 |
| **Comparison reports** | Drew, Dallas (decision-making) | Weeks 4–8 ongoing |
| **Recommended pipeline config** | All (the answer to "what settings work best") | Week 8 |

---

## 7. Open Questions

1. **Azure AI Search tier.** Free tier limits us to 3 indexes and 50MB. That's tight for shadow indexing. I recommend Basic ($75/mo) for the experimentation workflow. Need Brett + Dallas to confirm.

2. **Cross-encoder hosting.** The default model (`ms-marco-MiniLM-L-6-v2`) is trained on web search, not code. Should we try code-specific cross-encoders? Options are limited — most code search rerankers are proprietary. For MVP, the generic cross-encoder via Hugging Face API or a self-hosted container is fine.

3. **Summary vector value.** Greptile reported +12% similarity improvement with NL summaries. But that's on their dataset and their embedding model. We might see different results. The eval harness will tell us — comparison #4 is specifically designed for this.

4. **Eval dataset size.** The PRD requires 100+ queries. More is better for statistical significance, but manual construction is slow. I'll aim for 120–150 queries in the initial dataset and expand via the relevance feedback loop.

5. **Multi-repo evaluation.** Should queries be scoped to one repo or cross-repo? For the MVP, I'll scope each query to a single repo (via the `repo_id` filter). Cross-repo search is a valid use case but harder to evaluate — the relevance judgments require knowledge of all repos.

---

## 8. SQLite Search Backend (Added 2026-05-13)

Drew wants the system to work fully offline with zero Azure dependency. This section defines a SQLite-based retrieval backend that runs entirely locally, using **sqlite-vec** for vector similarity search and **SQLite FTS5** for BM25 full-text search, with manual RRF fusion in Python.

### 8.1 Motivation

Azure AI Search is the production path, but it has practical friction for development:
- Requires an Azure subscription and network connectivity.
- Basic tier costs ~$75/month even when idle.
- Free tier limits (3 indexes, 50MB) constrain shadow indexing experiments.
- Round-trip latency to Azure adds ~50–100ms per query, which slows eval iteration.

SQLite eliminates all of this. A single `.db` file on disk, zero infrastructure, sub-millisecond query latency for small-to-medium corpora. This is ideal for:
- Local development and debugging.
- Fast eval iteration (run hundreds of eval queries in seconds, not minutes).
- Offline work (airplane, train, café without VPN).
- CI/CD pipelines that need search tests without Azure credentials.
- Demos and onboarding — clone the repo, run the pipeline, no cloud setup.

### 8.2 Key Libraries

| Library | Purpose | Notes |
|---------|---------|-------|
| **sqlite-vec** | Vector similarity search (kNN) | SQLite extension by Alex Garcia. Supports cosine, L2, inner product distance. Virtual table interface. |
| **FTS5** | BM25 full-text search | Built into SQLite. Supports custom tokenizers, column weighting, BM25 scoring function. |
| **sqlite3** | Python standard library | No additional dependencies for the base driver. |

**sqlite-vec** is distributed as a loadable SQLite extension. We load it at connection time:

```python
import sqlite3
import sqlite_vec

db = sqlite3.connect("code_search.db")
db.enable_load_extension(True)
sqlite_vec.load(db)
```

### 8.3 SQLite Index Schema

The SQLite schema mirrors the Azure AI Search index fields so both backends produce identical `ScoredChunk` results.

#### 8.3.1 Chunk Storage Table

```sql
CREATE TABLE IF NOT EXISTS chunks (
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
    imports           TEXT,               -- JSON array, e.g. '["os", "sys"]'
    content_hash      TEXT NOT NULL,
    commit_sha        TEXT NOT NULL,
    embedding_model   TEXT NOT NULL,
    indexed_at        TEXT NOT NULL        -- ISO 8601
);

CREATE INDEX IF NOT EXISTS idx_chunks_repo ON chunks(repo_id);
CREATE INDEX IF NOT EXISTS idx_chunks_language ON chunks(language);
CREATE INDEX IF NOT EXISTS idx_chunks_file_path ON chunks(file_path);
CREATE INDEX IF NOT EXISTS idx_chunks_content_hash ON chunks(content_hash);
CREATE INDEX IF NOT EXISTS idx_chunks_node_type ON chunks(node_type);
```

#### 8.3.2 FTS5 Virtual Table (BM25 Search)

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    content,
    summary,
    file_path,
    content='chunks',
    content_rowid='rowid',
    tokenize='porter unicode61'
);
```

**Tokenizer choice:** `porter unicode61` applies Porter stemming (so "validates" matches "validation") and Unicode-aware tokenization. This is the closest equivalent to the Azure AI Search setup where `summary` uses `en.lucene` (which includes stemming) and `content` uses `standard.lucene`.

**FTS5 column weighting:** FTS5 doesn't support per-column weights in the index definition, but the `bm25()` function accepts column weights at query time:

```sql
SELECT rowid, bm25(chunks_fts, 1.0, 1.5, 2.0) AS score
FROM chunks_fts
WHERE chunks_fts MATCH ?
ORDER BY score
LIMIT ?;
```

Column order in the `bm25()` call matches the column order in the FTS5 definition: `content=1.0`, `summary=1.5`, `file_path=2.0`. This matches the Azure AI Search scoring profile weights exactly.

**Keeping FTS5 in sync:** FTS5 content tables require manual synchronization. We use triggers:

```sql
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, content, summary, file_path)
    VALUES (new.rowid, new.content, new.summary, new.file_path);
END;

CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, content, summary, file_path)
    VALUES ('delete', old.rowid, old.content, old.summary, old.file_path);
END;

CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, content, summary, file_path)
    VALUES ('delete', old.rowid, old.content, old.summary, old.file_path);
    INSERT INTO chunks_fts(rowid, content, summary, file_path)
    VALUES (new.rowid, new.content, new.summary, new.file_path);
END;
```

#### 8.3.3 sqlite-vec Virtual Tables (Vector Search)

sqlite-vec uses virtual tables for vector storage and kNN search. We create one per vector field:

```sql
CREATE VIRTUAL TABLE IF NOT EXISTS vec_content USING vec0(
    chunk_id TEXT PRIMARY KEY,
    embedding float[{dimensions}]  -- e.g. float[1024] for Voyage 3.5
);

CREATE VIRTUAL TABLE IF NOT EXISTS vec_summary USING vec0(
    chunk_id TEXT PRIMARY KEY,
    embedding float[{dimensions}]
);
```

`{dimensions}` is set at index creation time based on the embedding model. This mirrors Azure AI Search's `content_vector` and `summary_vector` fields.

**Insert vectors:**
```sql
INSERT INTO vec_content(chunk_id, embedding) VALUES (?, ?);
INSERT INTO vec_summary(chunk_id, embedding) VALUES (?, ?);
```

**kNN query:**
```sql
SELECT chunk_id, distance
FROM vec_content
WHERE embedding MATCH ?
    AND k = ?
ORDER BY distance;
```

sqlite-vec returns cosine distance (not similarity). We convert: `similarity = 1.0 - distance`.

#### 8.3.4 Metadata Tables (Replacing PostgreSQL Locally)

When running fully local, SQLite also stores the metadata that would otherwise live in PostgreSQL:

```sql
CREATE TABLE IF NOT EXISTS repos (
    repo_id           TEXT PRIMARY KEY,
    url               TEXT NOT NULL,
    branch            TEXT NOT NULL,
    last_indexed_sha  TEXT,
    last_indexed_at   TEXT,
    status            TEXT DEFAULT 'new'
);

CREATE TABLE IF NOT EXISTS indexing_runs (
    run_id            TEXT PRIMARY KEY,  -- UUID as text
    repo_id           TEXT REFERENCES repos(repo_id),
    started_at        TEXT NOT NULL,
    completed_at      TEXT,
    files_processed   INTEGER,
    chunks_created    INTEGER,
    embeddings_computed INTEGER,
    embeddings_cached INTEGER,
    cost_estimate     REAL,
    config_snapshot   TEXT NOT NULL      -- JSON
);

CREATE TABLE IF NOT EXISTS chunk_cache (
    content_hash      TEXT NOT NULL,
    embedding_model   TEXT NOT NULL,
    embedding_vector  BLOB,             -- raw float bytes
    created_at        TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (content_hash, embedding_model)
);

CREATE TABLE IF NOT EXISTS summary_cache (
    content_hash      TEXT NOT NULL,
    prompt_version    TEXT NOT NULL,
    summary_text      TEXT NOT NULL,
    model_id          TEXT NOT NULL,
    created_at        TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (content_hash, prompt_version)
);

CREATE TABLE IF NOT EXISTS eval_runs (
    run_id            TEXT PRIMARY KEY,
    config_snapshot   TEXT NOT NULL,
    dataset_version   TEXT NOT NULL,
    metrics_json      TEXT NOT NULL,
    created_at        TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS eval_judgments (
    judgment_id       TEXT PRIMARY KEY,
    query_text        TEXT NOT NULL,
    chunk_id          TEXT NOT NULL,
    relevance_score   INTEGER NOT NULL CHECK (relevance_score BETWEEN 0 AND 3),
    judged_by         TEXT NOT NULL,
    created_at        TEXT DEFAULT (datetime('now'))
);
```

This is the same schema as the PostgreSQL metadata tables, translated to SQLite types. The pipeline code uses the same abstract DB interface; only the connection string changes.

---

## 9. Backend Abstraction Layer (Added 2026-05-13)

### 9.1 RetrieverStrategy Protocol

Both Azure AI Search and SQLite implement the same `RetrieverStrategy` protocol defined in the architecture doc (section 3.2). No consumer — the eval harness, the API, the CLI — knows or cares which backend is active:

```python
class RetrieverStrategy(Protocol):
    strategy_id: str
    def retrieve(self, query: str, config: dict) -> list[ScoredChunk]: ...
```

### 9.2 Implementations

```python
# Azure AI Search backend
class AzureAISearchRetriever:
    """Retriever backed by Azure AI Search.
    
    Uses native hybrid queries (BM25 + vector + RRF in one API call).
    Supports all strategies: bm25_only, vector_only, hybrid_rrf, hybrid_rrf_summary.
    """
    strategy_id: str  # e.g. "azure_hybrid_rrf"
    
    def retrieve(self, query: str, config: dict) -> list[ScoredChunk]:
        # 1. Embed query
        # 2. Build Azure AI Search request (text + vector queries)
        # 3. Azure handles BM25 + vector + RRF fusion internally
        # 4. Map Azure response to list[ScoredChunk]
        ...


# SQLite backend
class SQLiteRetriever:
    """Retriever backed by SQLite + FTS5 + sqlite-vec.
    
    Runs BM25 and vector queries separately, then fuses via manual RRF.
    Supports the same strategies as AzureAISearchRetriever.
    """
    strategy_id: str  # e.g. "sqlite_hybrid_rrf"
    
    def retrieve(self, query: str, config: dict) -> list[ScoredChunk]:
        # 1. Embed query
        # 2. Run FTS5 BM25 query → ranked list A
        # 3. Run sqlite-vec kNN query → ranked list B
        # 4. Fuse via manual RRF (see Section 10)
        # 5. Map to list[ScoredChunk]
        ...
```

### 9.3 Registry Integration

Both backends register in the existing `RETRIEVER_REGISTRY`:

```python
RETRIEVER_REGISTRY: dict[str, type[RetrieverStrategy]] = {
    # Azure AI Search backends
    "azure_bm25_only":          AzureAISearchRetriever,
    "azure_vector_only":        AzureAISearchRetriever,
    "azure_hybrid_rrf":         AzureAISearchRetriever,
    "azure_hybrid_rrf_summary": AzureAISearchRetriever,
    
    # SQLite backends
    "sqlite_bm25_only":         SQLiteRetriever,
    "sqlite_vector_only":       SQLiteRetriever,
    "sqlite_hybrid_rrf":        SQLiteRetriever,
    "sqlite_hybrid_rrf_summary": SQLiteRetriever,
}
```

The strategy ID encodes both the backend and the retrieval method. The YAML config selects it:

```yaml
# Azure config
retriever:
  strategy: azure_hybrid_rrf
  search_service: ${AZURE_SEARCH_SERVICE}
  index_name: code-search-exp-01
  api_key_env: AZURE_SEARCH_API_KEY

# SQLite config (fully local)
retriever:
  strategy: sqlite_hybrid_rrf
  db_path: ./data/code_search.db
```

### 9.4 IndexWriter Abstraction

The same pattern applies to the IndexWriter. Both backends implement:

```python
class IndexWriterStrategy(Protocol):
    strategy_id: str
    def write(self, chunks: list[Chunk], summaries: list[Summary],
              embeddings: list[list[float]], config: dict) -> WriteReport: ...
    def delete(self, repo_id: str, file_path: str, config: dict) -> int: ...
```

Implementations:
- `AzureAISearchIndexWriter` — upserts to Azure AI Search via the REST API.
- `SQLiteIndexWriter` — inserts into the `chunks` table, `vec_content`, `vec_summary`, and triggers populate `chunks_fts`.

### 9.5 RankerStrategy Compatibility

Rerankers are backend-agnostic. They receive `list[ScoredChunk]` and return `list[ScoredChunk]`. The cross-encoder, LLM reranker, and passthrough strategies work identically regardless of whether the candidates came from Azure AI Search or SQLite.

The one exception is `azure_semantic` — Azure's built-in semantic ranker only works with Azure AI Search. When the SQLite backend is active, `azure_semantic` is not available. The config validator will reject this combination.

---

## 10. SQLite RRF Implementation (Added 2026-05-13)

Azure AI Search handles RRF internally for hybrid queries. SQLite doesn't — we implement it manually. This is actually an advantage: we control the formula precisely and can tune parameters that Azure treats as a black box.

### 10.1 The Algorithm

```python
def reciprocal_rank_fusion(
    ranked_lists: list[list[tuple[str, float]]],
    k: int = 60,
    top_n: int = 100,
) -> list[tuple[str, float]]:
    """Fuse multiple ranked lists using Reciprocal Rank Fusion.
    
    Args:
        ranked_lists: Each list is [(chunk_id, original_score), ...] sorted by rank.
        k: RRF constant. Higher k → more democratic fusion (less top-heavy).
        top_n: Number of fused results to return.
    
    Returns:
        List of (chunk_id, rrf_score) sorted by rrf_score descending.
    """
    fused_scores: dict[str, float] = {}
    
    for ranked_list in ranked_lists:
        for rank_position, (chunk_id, _original_score) in enumerate(ranked_list):
            # RRF formula: 1 / (k + rank), where rank is 1-based
            rrf_contribution = 1.0 / (k + rank_position + 1)
            fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + rrf_contribution
    
    # Sort by fused score, descending
    fused = sorted(fused_scores.items(), key=lambda x: x[1], reverse=True)
    return fused[:top_n]
```

### 10.2 Query Flow for `sqlite_hybrid_rrf`

```python
def sqlite_hybrid_retrieve(
    query: str,
    query_vector: list[float],
    db: sqlite3.Connection,
    top_k: int = 100,
    rrf_k: int = 60,
    filters: dict | None = None,
) -> list[ScoredChunk]:
    """Execute hybrid retrieval against SQLite."""
    
    # Step 1: BM25 retrieval via FTS5
    bm25_results = _fts5_search(db, query, top_k, filters)
    
    # Step 2: Vector retrieval via sqlite-vec
    vector_results = _vec_search(db, query_vector, "vec_content", top_k, filters)
    
    # Step 3: (Optional) Summary vector retrieval
    # Only if strategy is sqlite_hybrid_rrf_summary
    summary_results = _vec_search(db, query_vector, "vec_summary", top_k, filters)
    
    # Step 4: Fuse via RRF
    ranked_lists = [bm25_results, vector_results]
    if summary_results:
        ranked_lists.append(summary_results)
    
    fused = reciprocal_rank_fusion(ranked_lists, k=rrf_k, top_n=top_k)
    
    # Step 5: Hydrate chunk data
    chunk_ids = [cid for cid, _ in fused]
    chunks = _load_chunks(db, chunk_ids)
    
    return [
        ScoredChunk(
            chunk=chunks[cid],
            score=score,
            source=_source_label(cid, bm25_results, vector_results, summary_results),
        )
        for cid, score in fused
        if cid in chunks
    ]
```

### 10.3 FTS5 BM25 Query with Filters

```python
def _fts5_search(
    db: sqlite3.Connection,
    query: str,
    top_k: int,
    filters: dict | None,
) -> list[tuple[str, float]]:
    """Run BM25 search via FTS5, applying filters via JOIN."""
    
    # FTS5 query with column weights matching Azure scoring profile
    sql = """
        SELECT c.id, bm25(chunks_fts, 1.0, 1.5, 2.0) AS score
        FROM chunks_fts
        JOIN chunks c ON c.rowid = chunks_fts.rowid
        WHERE chunks_fts MATCH ?
    """
    params: list = [query]
    
    if filters:
        if "repo_id" in filters:
            sql += " AND c.repo_id = ?"
            params.append(filters["repo_id"])
        if "language" in filters:
            sql += " AND c.language = ?"
            params.append(filters["language"])
    
    sql += " ORDER BY score LIMIT ?"
    params.append(top_k)
    
    rows = db.execute(sql, params).fetchall()
    return [(row[0], row[1]) for row in rows]
```

### 10.4 sqlite-vec Vector Query with Filters

sqlite-vec's virtual table doesn't support arbitrary filter predicates in the kNN query itself. We handle filtering in two ways:

**Small filter sets (< 10K chunks):** Post-filter — retrieve more candidates than needed (`k * 3`), then filter and trim:

```python
def _vec_search(
    db: sqlite3.Connection,
    query_vector: list[float],
    table: str,
    top_k: int,
    filters: dict | None,
) -> list[tuple[str, float]]:
    """Run vector kNN search via sqlite-vec."""
    import struct
    
    # Serialize vector to bytes (sqlite-vec expects raw float32)
    vec_bytes = struct.pack(f"{len(query_vector)}f", *query_vector)
    
    # Over-fetch to account for post-filtering
    fetch_k = top_k * 3 if filters else top_k
    
    sql = f"""
        SELECT v.chunk_id, v.distance
        FROM {table} v
        WHERE v.embedding MATCH ?
            AND k = ?
        ORDER BY v.distance
    """
    rows = db.execute(sql, [vec_bytes, fetch_k]).fetchall()
    
    if filters:
        # Post-filter by joining against chunks table
        chunk_ids = [r[0] for r in rows]
        if not chunk_ids:
            return []
        
        placeholders = ",".join("?" * len(chunk_ids))
        filter_sql = f"SELECT id FROM chunks WHERE id IN ({placeholders})"
        filter_params = list(chunk_ids)
        
        if "repo_id" in filters:
            filter_sql += " AND repo_id = ?"
            filter_params.append(filters["repo_id"])
        if "language" in filters:
            filter_sql += " AND language = ?"
            filter_params.append(filters["language"])
        
        valid_ids = {r[0] for r in db.execute(filter_sql, filter_params).fetchall()}
        rows = [(cid, dist) for cid, dist in rows if cid in valid_ids]
    
    # Convert distance to similarity and return top_k
    results = [(cid, 1.0 - dist) for cid, dist in rows[:top_k]]
    return results
```

**Note on filtering performance:** For the MVP corpus (5–10 repos, <1M chunks), post-filtering is perfectly adequate. If we scale to larger corpora on the SQLite backend, we'd partition into separate databases per repo. But that's not an MVP concern.

### 10.5 Why Manual RRF Is Actually Better for Experimentation

Azure AI Search hard-codes $k=60$ and gives no access to the per-list scores or ranks before fusion. With our manual implementation:

1. **$k$ is tunable per query.** We can sweep $k \in \{1, 5, 10, 20, 30, 60, 100\}$ without reindexing.
2. **Per-list ranks are visible.** We can log where each result ranked in BM25 vs. vector before fusion — invaluable for debugging why a result ranked where it did.
3. **Weighted RRF is possible.** The standard formula weights all lists equally. We could test a weighted variant: $RRF(d) = \sum_{r \in R} w_r \cdot \frac{1}{k + rank_r(d)}$ where $w_r$ gives more weight to BM25 or vector based on query type.
4. **Custom fusion strategies are trivial.** Want to try CombMNZ, CombSUM, or a learned fusion model? Swap the function. Azure's black box doesn't allow this.

This makes the SQLite backend the preferred environment for retrieval experiments, with Azure AI Search reserved for production deployment validation.

---

## 11. Evaluation Consistency Across Backends (Added 2026-05-13)

### 11.1 Same Harness, Same Dataset, Same Metrics

The eval harness (Section 3) is backend-agnostic. It calls `retriever.retrieve(query, config)` and receives `list[ScoredChunk]`. It computes MRR, NDCG@10, Recall@100 the same way regardless of whether the retriever is `AzureAISearchRetriever` or `SQLiteRetriever`.

**What stays constant across backends:**
- Eval dataset (`eval/dataset.json`) — same queries, same relevance judgments.
- Metrics computation (MRR, NDCG@10, etc.) — same formulas.
- Query embedding — same model, same vectors.
- Reranking — same cross-encoder model and parameters.

**What varies:**
- The retriever backend (Azure AI Search vs. SQLite).
- BM25 implementation details (Lucene's BM25 in Azure vs. FTS5's BM25 in SQLite — slightly different tokenization and scoring).
- Vector search implementation (HNSW in Azure vs. exact/approximate kNN in sqlite-vec).
- RRF implementation (Azure's internal vs. our Python implementation).

### 11.2 Backend as an Eval Variable

We add `backend` as a tracked variable in eval runs:

```json
{
  "run_id": "...",
  "config_snapshot": {
    "retriever": {
      "strategy": "sqlite_hybrid_rrf",
      "backend": "sqlite"
    }
  },
  "metrics": { "mrr": 0.72, "ndcg_10": 0.65 }
}
```

The delta report can now compare across backends:

```
Comparison: azure_hybrid_rrf vs sqlite_hybrid_rrf
Variable changed: backend (Azure AI Search → SQLite)
Dataset: v1.0 (142 queries)

                  Azure       SQLite      Delta
MRR               0.71        0.72        +0.01
NDCG@10           0.63        0.65        +0.02
Recall@100        0.84        0.82        -0.02
Latency p50       62ms        8ms         -54ms
Latency p95       180ms       22ms        -158ms
```

### 11.3 Expected Differences and What They Mean

| Observation | Likely Cause | Action |
|-------------|-------------|--------|
| SQLite MRR ≈ Azure MRR (±0.02) | RRF is robust to BM25/vector implementation differences. Expected outcome. | None — backends are interchangeable for quality. |
| SQLite MRR > Azure MRR | Tunable $k$ in SQLite found a better operating point than Azure's fixed $k=60$. | Interesting result. Report optimal $k$ value. |
| Azure MRR > SQLite MRR by >0.05 | Azure's HNSW recall is better than sqlite-vec's, or Azure's BM25 tokenization/stemming is significantly different. | Investigate: check recall@100 (retrieval ceiling). If Azure recall@100 >> SQLite recall@100, the vector index quality differs. |
| SQLite latency << Azure latency | Expected — no network round-trip, no HTTP overhead. | Use SQLite for eval iteration, Azure for production validation. |

### 11.4 Cross-Backend Experiment Value

This comparison is genuinely useful beyond just "does the local version work." It tells us:

1. **How much does Azure's managed HNSW matter?** If SQLite's exact kNN (or flat index) produces similar recall, HNSW tuning is not a priority.
2. **Is RRF $k=60$ optimal?** The SQLite backend lets us sweep $k$. If we find $k=30$ is better, we know Azure's fixed $k=60$ is leaving quality on the table (and we can't fix it there).
3. **Are BM25 analyzer differences material?** Azure uses Lucene analyzers; FTS5 uses Porter stemming. If results differ significantly, the BM25 configuration matters more than we assumed.

---

## 12. Backend Tradeoffs (Added 2026-05-13)

### 12.1 When to Use Each Backend

| Criterion | SQLite | Azure AI Search |
|-----------|--------|-----------------|
| **Setup time** | Zero — `pip install sqlite-vec`, done | Provision Azure resource, configure keys, wait for deployment |
| **Cost** | Free | Free tier (limited) or Basic ~$75/mo |
| **Network required** | No | Yes |
| **Query latency** | <10ms (local disk I/O) | 50–200ms (network round-trip) |
| **Eval iteration speed** | Run 100 queries in <2 seconds | Run 100 queries in 10–30 seconds |
| **Max corpus size (practical)** | ~500K chunks (single-file DB, memory-constrained kNN) | Millions of chunks (managed HNSW, distributed) |
| **Multi-user concurrent access** | Single-writer (SQLite WAL helps but not designed for concurrency) | Fully concurrent, managed replication |
| **Built-in semantic ranker** | Not available | Available (Standard tier) |
| **HNSW index** | sqlite-vec uses flat or IVF index — exact kNN at small scale, approximate at larger scale | Managed HNSW with tunable m, efConstruction, efSearch |
| **RRF tunability** | Full control — tune $k$, add weights, swap fusion strategy | Black box — $k=60$ fixed, no weighted variant |
| **Shadow indexing** | Separate .db files, unlimited experiments | Limited by index count (3 Free, 15 Basic) |
| **Production readiness** | Development/experimentation only | Production-grade managed service |

### 12.2 Recommended Usage

| Scenario | Backend | Why |
|----------|---------|-----|
| Local development | SQLite | Zero setup, fast iteration |
| Running eval harness | SQLite | Sub-second query latency, faster sweeps |
| RRF parameter tuning | SQLite | $k$ is tunable; Azure's is fixed |
| Embedding model comparison | SQLite | Unlimited shadow indexes (just copy the .db file) |
| CI/CD search tests | SQLite | No Azure credentials needed in CI |
| Production deployment | Azure AI Search | Managed scaling, concurrency, SLA |
| Multi-user query interface | Azure AI Search | Concurrent reads, managed infra |
| Semantic ranker evaluation | Azure AI Search | Only available on Azure Standard tier |
| Demo to stakeholders | Either | SQLite for offline demo, Azure for "real" deployment |

### 12.3 Configuration Example

A complete local-only config (no Azure dependency at all):

```yaml
pipeline:
  backend: sqlite
  db_path: ./data/code_search.db

sync:
  repos:
    - url: https://github.com/pallets/flask
      branch: main
      label: flask

chunker:
  strategy: tree_sitter_function
  max_chunk_tokens: 1000

summarizer:
  strategy: llm_summary
  llm_model: gpt-4o-mini
  llm_endpoint: ${OPENAI_API_ENDPOINT}

embedder:
  strategy: openai_v3_small
  api_endpoint: ${OPENAI_API_ENDPOINT}
  dimensions: 1536

retriever:
  strategy: sqlite_hybrid_rrf
  db_path: ./data/code_search.db
  top_k: 100
  rrf_k: 60

ranker:
  strategy: cross_encoder
  model: cross-encoder/ms-marco-MiniLM-L-6-v2
  top_n_input: 50
  top_k_output: 10
```

Note: The summarizer and embedder still call external APIs (OpenAI). Fully offline operation would require self-hosted models (e.g., via Ollama for summarization, and a local embedding model via TEI). That's a separate concern from the search backend — the backend abstraction only covers index storage and retrieval.
