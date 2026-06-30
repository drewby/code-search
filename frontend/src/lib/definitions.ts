/** Metric and concept definitions drawn from the tutorial documentation. */

export const METRIC_DEFINITIONS: Record<string, { term: string; definition: string; target?: string }> = {
  mrr: {
    term: "MRR (Mean Reciprocal Rank)",
    definition: "Average of 1/rank of the first correct result across all queries. If the first relevant result is at position 3, that query contributes 1/3. Higher is better.",
    target: "0.7–0.8+",
  },
  ndcg_at_5: {
    term: "NDCG@5",
    definition: "Normalized Discounted Cumulative Gain at rank 5. Measures ranking quality with graded relevance — results at the top matter more. 1.0 = perfect ordering.",
    target: "0.5–0.7+",
  },
  ndcg_at_10: {
    term: "NDCG@10",
    definition: "Normalized Discounted Cumulative Gain at rank 10. The standard benchmark metric for code search evaluation. Accounts for both relevance grade and position.",
    target: "0.5–0.7+",
  },
  recall_at_10: {
    term: "Recall@10",
    definition: "Fraction of all relevant results that appear in the top 10. If there are 5 relevant chunks and 3 appear in top-10, recall@10 = 0.6.",
    target: "0.6–0.8+",
  },
  recall_at_100: {
    term: "Recall@100",
    definition: "The retrieval ceiling — if relevant code isn't in the top 100, no reranker can save it. This measures raw retrieval breadth.",
    target: "0.9+",
  },
  precision_at_10: {
    term: "Precision@10",
    definition: "Fraction of top-10 results that are actually relevant. High precision means less noise in results. Trade-off with recall.",
    target: "0.3–0.5+",
  },
  latency_p50: {
    term: "Latency p50",
    definition: "Median query latency. Embed ~30ms + search ~20ms + RRF ~5ms for typical hybrid search.",
    target: "50–150ms",
  },
  latency_p95: {
    term: "Latency p95",
    definition: "95th percentile latency. GitHub targets 'well under 1s' at 200M+ repos.",
    target: "200–500ms",
  },
};

export const RETRIEVAL_DEFINITIONS: Record<string, { term: string; definition: string }> = {
  hybrid_rrf: {
    term: "Hybrid RRF (Reciprocal Rank Fusion)",
    definition: "Combines BM25 lexical search with vector similarity search. Merges results using score = Σ 1/(60+rank). No tuning needed. Delivers +22% NDCG@5 and +40% recall@10 over vector-only.",
  },
  bm25: {
    term: "BM25 (Lexical Search)",
    definition: "Keyword search that ranks by term frequency and document rarity. Excels at exact identifiers, import paths, error messages, and rare tokens. Fast but misses conceptual similarity.",
  },
  vector: {
    term: "Vector (Semantic Search)",
    definition: "Converts code and queries to high-dimensional vectors; finds results by geometric closeness. Understands meaning and behavior. Misses exact identifier matches.",
  },
  cross_encoder: {
    term: "Cross-Encoder Reranking",
    definition: "Stage 2 ranking: takes the top ~50 candidates from retrieval and re-scores each (query, chunk) pair with a cross-attention model. Adds ~150ms but improves NDCG by 5–15%.",
  },
  passthrough: {
    term: "Passthrough (No Reranking)",
    definition: "Returns results exactly as scored by the retriever. Fastest option — no additional latency. Good baseline for measuring retriever quality alone.",
  },
};

export const PIPELINE_STAGES: Record<string, { icon: string; title: string; description: string; details: string }> = {
  sync: {
    icon: "🔔",
    title: "Sync",
    description: "Clone or pull the repository",
    details: "Detects changes via git diff against the last indexed SHA. Only changed files are processed. A typical commit touches 3–5 files out of thousands.",
  },
  chunk: {
    icon: "🌳",
    title: "Chunk",
    description: "Parse into AST-aware chunks",
    details: "Uses tree-sitter to parse code into syntax trees, then splits at function/class boundaries. Chunks target 500–1000 tokens. Tiny siblings merge; oversized nodes split recursively. Rich metadata (path, scope, imports) attached.",
  },
  enrich: {
    icon: "📝",
    title: "Enrich",
    description: "Generate summaries & metadata",
    details: "Optionally generates natural-language descriptions of code chunks. Greptile showed this yields +12% similarity vs raw code by bridging the query/code vocabulary gap.",
  },
  embed: {
    icon: "🧮",
    title: "Embed",
    description: "Convert chunks to vectors",
    details: "Computes embedding vectors using the configured model. Chunk-hash deduplication skips re-embedding unchanged chunks — typically saving >99% of API calls per commit.",
  },
  index: {
    icon: "🗄️",
    title: "Index",
    description: "Store in vector + keyword index",
    details: "Upserts chunks into the vector database with BM25 keyword index. ID = SHA256(repo+path+chunk_idx+model_ver) for idempotent processing. Supports both SQLite (local) and Azure AI Search (production).",
  },
};

export const CHUNKING_INFO = {
  title: "AST-Aware Chunking",
  description: "Function-level chunking is the sweet spot. File-level drops similarity (0.768→0.739). Line-level loses context. Multi-scale indexing (multiple sizes + RRF fusion) improves retrieval by 1–37%.",
};

export const EMBEDDING_INFO = {
  title: "Embedding Models",
  models: [
    { name: "Voyage Code 3", ndcg: "92.3%", dims: 1024, note: "Best for code (direct API)" },
    { name: "text-embedding-3-small", ndcg: "~75%", dims: 1536, note: "Current model (Azure)" },
    { name: "OpenAI v3-large", ndcg: "78.5%", dims: 3072, note: "Available on Azure" },
    { name: "Cohere Embed v4", ndcg: "Strong", dims: 1024, note: "128K context (Azure Foundry)" },
  ],
  insight: "Voyage Code 3 binary 256-dim outperforms OpenAI v3-large float 3072-dim by 4.81% at 1/384th storage.",
};
