import { useState } from "react";
import CodeBlock from "../components/CodeBlock";
import InfoTooltip from "../components/InfoTooltip";
import { fetchSearch, fetchCompare, fetchQueryHistory, type SearchResponse, type SearchResult, type QueryHistoryItem } from "../api";
import { RETRIEVAL_DEFINITIONS } from "../lib/definitions";

export default function Search() {
  const [query, setQuery] = useState("");
  const [repo, setRepo] = useState("");
  const [language, setLanguage] = useState("");
  const [retriever, setRetriever] = useState("sqlite_hybrid_rrf");
  const [ranker, setRanker] = useState("passthrough");
  const [results, setResults] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [history, setHistory] = useState<QueryHistoryItem[]>([]);
  const [showHistory, setShowHistory] = useState(false);
  const [compareMode, setCompareMode] = useState(false);
  const [retrieverB, setRetrieverB] = useState("sqlite_bm25_only");
  const [compareResults, setCompareResults] = useState<any>(null);

  async function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    setError("");
    setResults(null);
    setCompareResults(null);
    try {
      if (compareMode) {
        const data = await fetchCompare({
          q: query,
          retriever_a: retriever,
          ranker_a: ranker,
          retriever_b: retrieverB,
          ranker_b: ranker,
          top_k: 10,
        });
        setCompareResults(data);
      } else {
        const data = await fetchSearch({
          q: query,
          repo: repo || undefined,
          language: language || undefined,
          retriever,
          ranker,
          top_k: 10,
        });
        setResults(data);
      }
    } catch (e: any) {
      setError(e.message);
    }
    setLoading(false);
  }

  function loadHistory() {
    fetchQueryHistory(20)
      .then((h) => {
        setHistory(h.queries);
        setShowHistory(true);
      })
      .catch(() => {});
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold">Search</h2>
        <button
          onClick={loadHistory}
          className="text-xs text-gray-500 hover:text-gray-300"
        >
          History
        </button>
      </div>

      {/* Search form */}
      <form onSubmit={handleSearch} className="space-y-3">
        <div className="flex gap-2">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search code..."
            className="flex-1 bg-gray-900 border border-gray-700 rounded px-3 py-2 text-sm text-gray-100 placeholder-gray-600 focus:border-indigo-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={loading}
            className="px-4 py-2 bg-indigo-600 text-white text-sm rounded hover:bg-indigo-500 disabled:opacity-50"
          >
            {loading ? "…" : "Search"}
          </button>
        </div>

        <div className="flex flex-wrap gap-2 text-xs items-center">
          <input
            type="text"
            value={repo}
            onChange={(e) => setRepo(e.target.value)}
            placeholder="Repo filter"
            className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-gray-300 w-32"
          />
          <input
            type="text"
            value={language}
            onChange={(e) => setLanguage(e.target.value)}
            placeholder="Language"
            className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-gray-300 w-28"
          />
          <InfoTooltip
            term={RETRIEVAL_DEFINITIONS[retriever === "sqlite_hybrid_rrf" ? "hybrid_rrf" : retriever === "sqlite_vector_only" ? "vector" : "bm25"].term}
            definition={RETRIEVAL_DEFINITIONS[retriever === "sqlite_hybrid_rrf" ? "hybrid_rrf" : retriever === "sqlite_vector_only" ? "vector" : "bm25"].definition}
          >
            <select
              value={retriever}
              onChange={(e) => setRetriever(e.target.value)}
              className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-gray-300"
            >
              <option value="sqlite_hybrid_rrf">Hybrid RRF</option>
              <option value="sqlite_vector_only">Vector Only</option>
              <option value="sqlite_bm25_only">BM25 Only</option>
            </select>
          </InfoTooltip>
          <InfoTooltip
            term={RETRIEVAL_DEFINITIONS[ranker === "cross_encoder" ? "cross_encoder" : "passthrough"].term}
            definition={RETRIEVAL_DEFINITIONS[ranker === "cross_encoder" ? "cross_encoder" : "passthrough"].definition}
          >
            <select
              value={ranker}
              onChange={(e) => setRanker(e.target.value)}
              className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-gray-300"
            >
            <option value="passthrough">Passthrough</option>
            <option value="cross_encoder">Cross Encoder</option>
          </select>
          </InfoTooltip>
          <label className="flex items-center gap-1 text-gray-400">
            <input
              type="checkbox"
              checked={compareMode}
              onChange={(e) => setCompareMode(e.target.checked)}
              className="rounded border-gray-700"
            />
            Compare
          </label>
          {compareMode && (
            <select
              value={retrieverB}
              onChange={(e) => setRetrieverB(e.target.value)}
              className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-gray-300"
            >
              <option value="sqlite_bm25_only">BM25 Only (B)</option>
              <option value="sqlite_vector_only">Vector Only (B)</option>
              <option value="sqlite_hybrid_rrf">Hybrid RRF (B)</option>
            </select>
          )}
        </div>
      </form>

      {error && <p className="text-red-400 text-sm">{error}</p>}

      {/* Single results */}
      {results && (
        <div className="space-y-3">
          <p className="text-xs text-gray-500">
            {results.metadata.total_results} results · {results.metadata.retriever_strategy} ·{" "}
            {results.metadata.latency.total_ms}ms
          </p>
          {results.results.map((r) => (
            <ResultCard key={r.chunk_id} result={r} />
          ))}
        </div>
      )}

      {/* Compare results */}
      {compareResults && (
        <div className="space-y-4">
          <p className="text-xs text-gray-500">
            Overlap: Jaccard {compareResults.overlap?.jaccard_similarity?.toFixed(3)} ·{" "}
            {compareResults.overlap?.shared_chunk_ids?.length} shared chunks
          </p>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <h4 className="text-sm font-medium text-gray-400 mb-2">
                Config A ({compareResults.config_a?.metadata?.retriever_strategy})
              </h4>
              {compareResults.config_a?.results?.slice(0, 5).map((r: any) => (
                <ResultCard key={r.chunk_id} result={r} />
              ))}
            </div>
            <div>
              <h4 className="text-sm font-medium text-gray-400 mb-2">
                Config B ({compareResults.config_b?.metadata?.retriever_strategy})
              </h4>
              {compareResults.config_b?.results?.slice(0, 5).map((r: any) => (
                <ResultCard key={r.chunk_id} result={r} />
              ))}
            </div>
          </div>
        </div>
      )}

      {/* History panel */}
      {showHistory && (
        <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-medium text-gray-400">Recent Queries</h3>
            <button onClick={() => setShowHistory(false)} className="text-xs text-gray-600 hover:text-gray-400">
              Close
            </button>
          </div>
          <div className="space-y-1 max-h-48 overflow-y-auto">
            {history.map((h) => (
              <div
                key={h.query_id}
                className="flex items-center justify-between text-xs text-gray-400 hover:bg-gray-800 px-2 py-1 rounded cursor-pointer"
                onClick={() => {
                  setQuery(h.query);
                  setShowHistory(false);
                }}
              >
                <span className="truncate">{h.query}</span>
                <span className="text-gray-600 ml-2">{h.result_count} results · {h.total_latency_ms}ms</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function ResultCard({ result }: { result: SearchResult }) {
  return (
    <div className="bg-gray-900 border border-gray-800 rounded-lg p-3 space-y-2">
      <div className="flex items-center justify-between text-xs">
        <span className="text-indigo-400 font-mono">
          {result.file_path}:{result.start_line}-{result.end_line}
        </span>
        <span className="text-gray-600">
          {result.retrieval_source && `${result.retrieval_source} · `}
          {Object.entries(result.scores || {})
            .map(([k, v]) => `${k}: ${(v as number).toFixed(3)}`)
            .join(" · ")}
        </span>
      </div>
      {result.parent_scope && (
        <p className="text-xs text-gray-500">↳ {result.parent_scope}</p>
      )}
      <CodeBlock code={result.content} language={result.language} startLine={result.start_line} />
    </div>
  );
}
