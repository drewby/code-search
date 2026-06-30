/** Fetch wrappers for the CodeSearch API. */

const BASE = "/api";

async function get<T>(path: string, params?: Record<string, string | number | undefined>): Promise<T> {
  const url = new URL(path, window.location.origin);
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
    }
  }
  const res = await fetch(url.toString());
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

async function post<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

// --- Stats ---
export interface Stats {
  repos: number;
  indexing_runs: number;
  chunk_cache: number;
  enrichment_cache: number;
  query_history: number;
  eval_runs: number;
  [key: string]: number;
}

export function fetchStats(): Promise<Stats> {
  return get<Stats>(`${BASE}/stats`);
}

// --- Search ---
export interface SearchResult {
  chunk_id: string;
  repo_id: string;
  file_path: string;
  language: string;
  content: string;
  summary?: string;
  start_line: number;
  end_line: number;
  parent_scope?: string;
  scores: Record<string, number>;
  retrieval_source: string;
}

export interface SearchResponse {
  query_id: string;
  query: string;
  results: SearchResult[];
  metadata: {
    total_results: number;
    retriever_strategy: string;
    ranker_strategy: string;
    latency: { embed_ms?: number; retrieve_ms: number; rerank_ms: number; total_ms: number };
  };
}

export interface SearchParams {
  q: string;
  repo?: string;
  language?: string;
  path_prefix?: string;
  retriever?: string;
  ranker?: string;
  top_k?: number;
}

export function fetchSearch(params: SearchParams): Promise<SearchResponse> {
  return get<SearchResponse>(`${BASE}/search`, params as unknown as Record<string, string | number | undefined>);
}

export function fetchCompare(params: {
  q: string;
  retriever_a: string;
  ranker_a?: string;
  retriever_b: string;
  ranker_b?: string;
  top_k?: number;
}): Promise<any> {
  return get<any>(`${BASE}/search/compare`, params as Record<string, string | number | undefined>);
}

// --- Pipeline ---
export interface PipelineRun {
  run_id: string;
  repo_id: string;
  status: string;
  started_at: string;
  completed_at?: string;
  files_processed: number;
  chunks_created: number;
  embeddings_computed: number;
  embeddings_cached: number;
}

export function fetchPipelineRuns(): Promise<{ runs: PipelineRun[]; total: number }> {
  return get<{ runs: PipelineRun[]; total: number }>(`${BASE}/pipeline/runs`);
}

export function fetchStrategies(): Promise<{ stages: Record<string, { strategy_id: string; name: string }[]> }> {
  return get<any>(`${BASE}/pipeline/strategies`);
}

export function triggerPipeline(body: {
  config_path?: string;
  repo?: string;
  incremental?: boolean;
  chunker_strategy?: string;
  max_chunk_tokens?: number;
  min_chunk_tokens?: number;
  overlap_tokens?: number;
  enrichment_enabled?: boolean;
}): Promise<Response> {
  return fetch(`${BASE}/pipeline/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

// --- Eval ---
export interface EvalRun {
  run_id: string;
  status: string;
  config_snapshot: Record<string, unknown>;
  dataset_version: string;
  metrics: {
    mrr?: number;
    ndcg_at_5?: number;
    ndcg_at_10?: number;
    recall_at_10?: number;
    precision_at_10?: number;
    latency_p50_ms?: number;
  };
  per_query_type?: Record<string, unknown>;
  created_at: string;
}

export function fetchEvalResults(limit = 20, offset = 0): Promise<{ results: EvalRun[]; total: number }> {
  return get<{ results: EvalRun[]; total: number }>(`${BASE}/eval/results`, { limit, offset });
}

export function triggerEval(compareTo?: string, config?: { retriever?: string; ranker?: string; top_k?: number }): Promise<EvalRun> {
  return get<EvalRun>(`${BASE}/eval/run`, {
    compare_to: compareTo,
    retriever: config?.retriever,
    ranker: config?.ranker,
    top_k: config?.top_k,
  });
}

// --- Chunks (data explorer) ---
export interface ChunkEnrichment {
  type: string;
  field: string;
  text: string;
  model?: string;
}

export interface Chunk {
  chunk_id: string;
  repo_id: string;
  file_path: string;
  language: string;
  content: string;
  summary?: string;
  start_line: number;
  end_line: number;
  token_count?: number;
  content_hash?: string;
  parent_scope?: string;
  node_type?: string;
  enrichments?: ChunkEnrichment[];
}

export interface Facets {
  repos: string[];
  languages: string[];
  node_types: string[];
}

export function fetchFacets(): Promise<Facets> {
  return get<Facets>(`${BASE}/chunks/facets`);
}

export function fetchChunks(params: {
  limit?: number;
  offset?: number;
  repo?: string;
  language?: string;
  file_path?: string;
  node_type?: string;
}): Promise<{ chunks: Chunk[]; total: number }> {
  return get<{ chunks: Chunk[]; total: number }>(`${BASE}/chunks`, params as Record<string, string | number | undefined>);
}

export function fetchChunkDetail(chunkId: string): Promise<Chunk & { vector_stats?: { dimensions: number; norm: number }; enrichments?: ChunkEnrichment[] }> {
  return get<any>(`${BASE}/chunks/${chunkId}`);
}

// --- Query history ---
export interface QueryHistoryItem {
  query_id: string;
  query: string;
  filters?: Record<string, unknown>;
  strategy?: Record<string, unknown>;
  result_count: number;
  total_latency_ms: number;
  created_at: string;
}

export function fetchQueryHistory(limit = 20): Promise<{ queries: QueryHistoryItem[]; total: number }> {
  return get<{ queries: QueryHistoryItem[]; total: number }>(`${BASE}/query-history`, { limit });
}

// --- Experiments ---
export interface Experiment {
  experiment_id: string;
  name: string;
  hypothesis: string;
  changes: string;
  config: Record<string, unknown>;
  baseline_run_id: string | null;
  eval_run_id: string | null;
  status: string;
  outcome: string | null;
  metrics: Record<string, number> | null;
  baseline_metrics: Record<string, number> | null;
  created_at: string;
  completed_at: string | null;
}

export function fetchExperiments(limit = 50): Promise<{ experiments: Experiment[]; total: number }> {
  return get<{ experiments: Experiment[]; total: number }>("/api/experiments", { limit });
}

export function createExperiment(body: {
  name: string;
  hypothesis: string;
  changes: string;
  config: Record<string, unknown>;
  baseline_run_id?: string;
}): Promise<Experiment> {
  return post<Experiment>("/api/experiments", body);
}

// --- Config ---
export interface RepoInfo {
  repo_id: string;
  url: string;
  branch: string;
}

export interface PipelineConfigResponse {
  repos: RepoInfo[];
  sync: {
    repos_dir: string;
    max_file_size_bytes: number;
    exclude_patterns: string[];
  };
  tokenizer: Record<string, unknown>;
  chunker: {
    strategy: string;
    max_chunk_tokens: number;
    min_chunk_tokens: number;
    overlap_tokens: number;
  };
  enrichments: { type: string; field_name: string; language: string; enabled: boolean }[];
  embedder: {
    model_id: string;
    batch_size: number;
    max_retries: number;
    rpm: number;
    dimensions: number | null;
  };
  index: { target: string; db_path: string };
  retriever: { strategy: string; [key: string]: unknown };
  ranker: { strategy: string; [key: string]: unknown };
  metadata_db: string;
}

export function fetchConfig(): Promise<PipelineConfigResponse> {
  return get<PipelineConfigResponse>(`${BASE}/config`);
}

export function addRepo(body: { url: string; branch?: string; repo_id?: string }): Promise<RepoInfo> {
  return post<RepoInfo>(`${BASE}/config/repos`, body);
}

async function del<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) throw new Error(`API ${res.status}: ${await res.text()}`);
  return res.json();
}

export function removeRepo(repoId: string): Promise<{ status: string; repo_id: string }> {
  return del<{ status: string; repo_id: string }>(`${BASE}/config/repos`, { repo_id: repoId });
}
