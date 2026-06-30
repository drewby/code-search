import { useEffect, useState, useRef } from "react";
import MetricCard from "../components/MetricCard";
import InfoTooltip from "../components/InfoTooltip";
import { fetchPipelineRuns, triggerPipeline, type PipelineRun } from "../api";
import { PIPELINE_STAGES, CHUNKING_INFO, EMBEDDING_INFO } from "../lib/definitions";

const STAGES = ["Sync", "Chunk", "Enrich", "Embed", "Index"];

interface PipelineEvent {
  event: string;
  data: Record<string, unknown>;
}

interface RunSummary {
  files_processed: number;
  chunks_created: number;
  embeddings_computed: number;
  embeddings_cached: number;
  repos_processed: number;
  duration_seconds: number | null;
  status: string;
}

export default function Pipeline() {
  const [runs, setRuns] = useState<PipelineRun[]>([]);
  const [running, setRunning] = useState(false);
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [currentStage, setCurrentStage] = useState<string | null>(null);
  const [runSummary, setRunSummary] = useState<RunSummary | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const [showConfig, setShowConfig] = useState(false);

  // Pipeline config state
  const [chunkerStrategy, setChunkerStrategy] = useState("tree_sitter_function");
  const [maxTokens, setMaxTokens] = useState(1000);
  const [minTokens, setMinTokens] = useState(50);
  const [overlapTokens, setOverlapTokens] = useState(100);
  const [enrichmentEnabled, setEnrichmentEnabled] = useState(true);
  const [incremental, setIncremental] = useState(true);

  useEffect(() => {
    fetchPipelineRuns().then((r) => setRuns(r.runs)).catch(() => {});
  }, []);

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [events]);

  async function handleRun() {
    setRunning(true);
    setEvents([]);
    setCurrentStage(null);
    setRunSummary(null);
    try {
      const res = await triggerPipeline({
        incremental,
        chunker_strategy: chunkerStrategy,
        max_chunk_tokens: maxTokens,
        min_chunk_tokens: minTokens,
        overlap_tokens: overlapTokens,
        enrichment_enabled: enrichmentEnabled,
      });
      if (!res.ok) {
        const err = await res.text();
        setEvents([{ event: "error", data: { message: err } }]);
        setRunning(false);
        return;
      }
      // Stream SSE
      const reader = res.body?.getReader();
      if (!reader) {
        setEvents([{ event: "error", data: { message: "No response stream available" } }]);
        setRunning(false);
        return;
      }
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() || "";
        let currentEventName = "";
        for (const line of lines) {
          if (line.startsWith("event: ")) {
            currentEventName = line.slice(7).trim();
          } else if (line.startsWith("data: ")) {
            try {
              const data = JSON.parse(line.slice(6));
              const evt: PipelineEvent = { event: currentEventName || data.event || "unknown", data: data };
              setEvents((prev) => [...prev, evt]);
              if (evt.event.includes("start") || data.stage) {
                setCurrentStage(data.stage || evt.event);
              }
              // Capture final summary from pipeline_completed event
              if (evt.event === "pipeline_completed" && data.summary) {
                setRunSummary(data.summary as unknown as RunSummary);
              }
            } catch {}
            currentEventName = "";
          }
        }
      }
      // Refresh runs list
      fetchPipelineRuns().then((r) => setRuns(r.runs)).catch(() => {});
    } catch (e: any) {
      setEvents([{ event: "error", data: { message: e.message || "Pipeline request failed" } }]);
    }
    setRunning(false);
  }

  const lastRun = runs[0];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold">Pipeline</h2>
        <div className="flex items-center gap-2">
          <button
            onClick={() => setShowConfig(!showConfig)}
            className={`px-3 py-2 text-sm rounded border transition-colors ${
              showConfig
                ? "border-indigo-500 text-indigo-300 bg-indigo-600/10"
                : "border-gray-700 text-gray-400 hover:text-gray-200"
            }`}
          >
            ⚙️ Config
          </button>
          <button
            onClick={handleRun}
            disabled={running}
            className="px-4 py-2 bg-indigo-600 text-white text-sm rounded hover:bg-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {running ? "Running…" : "Run Pipeline"}
          </button>
        </div>
      </div>

      {/* Pipeline Configuration Panel */}
      {showConfig && (
        <div className="bg-gray-900 border border-indigo-500/30 rounded-lg p-4 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-indigo-300">Pipeline Configuration</h3>
            <p className="text-xs text-gray-500">Adjust parameters and re-run to see impact on chunking & indexing</p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {/* Chunking Strategy */}
            <div>
              <InfoTooltip term={CHUNKING_INFO.title} definition={CHUNKING_INFO.description}>
                <label className="block text-xs text-gray-400 mb-1">Chunking Strategy</label>
              </InfoTooltip>
              <select
                value={chunkerStrategy}
                onChange={(e) => setChunkerStrategy(e.target.value)}
                className="w-full bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm text-gray-200"
              >
                <option value="tree_sitter_function">Tree-sitter Function (recommended)</option>
                <option value="fixed_size">Fixed-Size Tokens</option>
              </select>
              <p className="text-[10px] text-gray-600 mt-1">
                {chunkerStrategy === "tree_sitter_function"
                  ? "AST-aware: splits at function/class boundaries. +4.3 Recall@5 vs fixed-size."
                  : "Simple token-count splits. No syntax awareness. Useful as baseline."}
              </p>
            </div>

            {/* Max Chunk Tokens */}
            <div>
              <label className="block text-xs text-gray-400 mb-1">Max Chunk Tokens</label>
              <input
                type="range"
                min={200}
                max={2000}
                step={100}
                value={maxTokens}
                onChange={(e) => setMaxTokens(Number(e.target.value))}
                className="w-full accent-indigo-500"
              />
              <div className="flex justify-between text-[10px] text-gray-600 mt-1">
                <span>200</span>
                <span className="text-indigo-400 font-medium">{maxTokens} tokens</span>
                <span>2000</span>
              </div>
              <p className="text-[10px] text-gray-600">
                Sweet spot: 500–1000. Larger chunks lose precision; smaller lose context.
              </p>
            </div>

            {/* Min Chunk Tokens */}
            <div>
              <label className="block text-xs text-gray-400 mb-1">Min Chunk Tokens</label>
              <input
                type="range"
                min={10}
                max={200}
                step={10}
                value={minTokens}
                onChange={(e) => setMinTokens(Number(e.target.value))}
                className="w-full accent-indigo-500"
              />
              <div className="flex justify-between text-[10px] text-gray-600 mt-1">
                <span>10</span>
                <span className="text-indigo-400 font-medium">{minTokens} tokens</span>
                <span>200</span>
              </div>
              <p className="text-[10px] text-gray-600">
                Chunks below this size merge with siblings to avoid noise.
              </p>
            </div>

            {/* Overlap Tokens */}
            <div>
              <label className="block text-xs text-gray-400 mb-1">Overlap Tokens</label>
              <input
                type="range"
                min={0}
                max={300}
                step={25}
                value={overlapTokens}
                onChange={(e) => setOverlapTokens(Number(e.target.value))}
                className="w-full accent-indigo-500"
              />
              <div className="flex justify-between text-[10px] text-gray-600 mt-1">
                <span>0</span>
                <span className="text-indigo-400 font-medium">{overlapTokens} tokens</span>
                <span>300</span>
              </div>
              <p className="text-[10px] text-gray-600">
                Context overlap between adjacent chunks. Helps cross-boundary queries.
              </p>
            </div>

            {/* Enrichment Toggle */}
            <div>
              <InfoTooltip
                term="NL Enrichment"
                definition="Generate natural-language descriptions of code chunks. Greptile showed +12% embedding similarity (0.815 vs 0.728) by bridging the query/code vocabulary gap."
              >
                <label className="block text-xs text-gray-400 mb-1">NL Summary Enrichment</label>
              </InfoTooltip>
              <label className="flex items-center gap-2 mt-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={enrichmentEnabled}
                  onChange={(e) => setEnrichmentEnabled(e.target.checked)}
                  className="rounded border-gray-700 accent-indigo-500"
                />
                <span className="text-sm text-gray-300">
                  {enrichmentEnabled ? "Enabled (+12% similarity, adds latency)" : "Disabled (faster, raw code only)"}
                </span>
              </label>
            </div>

            {/* Incremental Toggle */}
            <div>
              <InfoTooltip
                term="Incremental Indexing"
                definition="Only processes files changed since last indexed SHA. Uses git diff + chunk-hash dedup to skip >99% of embedding API calls per commit."
              >
                <label className="block text-xs text-gray-400 mb-1">Processing Mode</label>
              </InfoTooltip>
              <label className="flex items-center gap-2 mt-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={incremental}
                  onChange={(e) => setIncremental(e.target.checked)}
                  className="rounded border-gray-700 accent-indigo-500"
                />
                <span className="text-sm text-gray-300">
                  {incremental ? "Incremental (only changed files)" : "Full reindex (all files)"}
                </span>
              </label>
            </div>
          </div>

          {/* Embedding model info */}
          <div className="pt-3 border-t border-gray-800">
            <div className="flex items-center gap-2 mb-2">
              <span className="text-xs text-gray-400 font-medium">Embedding Model: text-embedding-3-small</span>
              <span className="text-[10px] px-1.5 py-0.5 bg-gray-800 border border-gray-700 rounded text-gray-500">1536 dims</span>
            </div>
            <p className="text-[10px] text-gray-600">
              💡 {EMBEDDING_INFO.insight}
            </p>
          </div>
        </div>
      )}

      {/* Stages visualization */}
      <div className="grid grid-cols-1 md:grid-cols-5 gap-3">
        {STAGES.map((stage) => {
          const stageInfo = PIPELINE_STAGES[stage.toLowerCase()];
          const isActive = currentStage?.toLowerCase().includes(stage.toLowerCase());
          return (
            <div
              key={stage}
              className={`rounded-lg border p-3 transition-colors ${
                isActive
                  ? "bg-indigo-600/20 border-indigo-500"
                  : "bg-gray-900 border-gray-800"
              }`}
            >
              <div className="flex items-center gap-2 mb-1">
                <span className="text-base">{stageInfo?.icon ?? "⚡"}</span>
                <span className={`text-sm font-medium ${isActive ? "text-indigo-300" : "text-gray-300"}`}>
                  {stage}
                </span>
              </div>
              <p className="text-xs text-gray-400 leading-relaxed">{stageInfo?.description}</p>
              {stageInfo?.details && (
                <p className="text-[10px] text-indigo-400/80 mt-2 leading-relaxed">{stageInfo.details}</p>
              )}
            </div>
          );
        })}
      </div>

      {/* Run Summary Banner — shows after pipeline completes */}
      {runSummary && (
        <div className={`rounded-lg border p-4 ${
          runSummary.status === "completed" ? "bg-green-900/10 border-green-700/40" : "bg-red-900/10 border-red-700/40"
        }`}>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-medium text-gray-200">
              {runSummary.status === "completed" ? "✅ Pipeline Complete" : "❌ Pipeline Failed"}
            </h3>
            {runSummary.duration_seconds != null && (
              <span className="text-xs text-gray-500">{runSummary.duration_seconds.toFixed(1)}s</span>
            )}
          </div>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <div className="text-center">
              <div className="text-lg font-semibold text-gray-200">{runSummary.files_processed}</div>
              <div className="text-[10px] text-gray-500 uppercase">Files</div>
            </div>
            <div className="text-center">
              <div className="text-lg font-semibold text-gray-200">{runSummary.chunks_created}</div>
              <div className="text-[10px] text-gray-500 uppercase">Chunks</div>
            </div>
            <div className="text-center">
              <div className="text-lg font-semibold text-indigo-400">{runSummary.embeddings_computed}</div>
              <div className="text-[10px] text-gray-500 uppercase">Embeddings (new)</div>
            </div>
            <div className="text-center">
              <div className="text-lg font-semibold text-green-400">{runSummary.embeddings_cached}</div>
              <div className="text-[10px] text-gray-500 uppercase">Skipped (cached)</div>
            </div>
            <div className="text-center">
              <div className="text-lg font-semibold text-green-400">
                {runSummary.embeddings_computed + runSummary.embeddings_cached > 0
                  ? Math.round((runSummary.embeddings_cached / (runSummary.embeddings_computed + runSummary.embeddings_cached)) * 100)
                  : 0}%
              </div>
              <div className="text-[10px] text-gray-500 uppercase">API Calls Saved</div>
            </div>
          </div>
          {runSummary.embeddings_cached > 0 && runSummary.embeddings_computed === 0 && (
            <p className="text-xs text-green-400/70 mt-3 text-center">
              Config unchanged — all {runSummary.embeddings_cached} embeddings served from cache. Zero API calls.
            </p>
          )}
        </div>
      )}

      {/* Pipeline architecture insight */}
      <div className="bg-gray-900/50 border border-gray-800 rounded-lg px-4 py-3 text-xs text-gray-400">
        <strong className="text-gray-300">How it works:</strong>{" "}
        Webhook → Queue → Chunker (tree-sitter AST) → Embed (AI Foundry) → Vector DB → Hybrid Search (BM25 + ANN + RRF) → Rerank.
        Chunk-hash deduplication skips unchanged code — typically saving &gt;99% of embedding API calls per commit.
      </div>

      {/* Last run stats */}
      {lastRun && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <MetricCard label="Status" value={lastRun.status} />
          <MetricCard label="Files" value={lastRun.files_processed} />
          <MetricCard label="Chunks" value={lastRun.chunks_created} />
          <MetricCard label="Embeddings" value={lastRun.embeddings_computed} />
          <MetricCard label="Cached" value={lastRun.embeddings_cached} />
        </div>
      )}

      {/* SSE event log */}
      {events.length > 0 && (
        <div className="bg-gray-900 border border-gray-800 rounded-lg">
          <div className="px-4 py-2 border-b border-gray-800 text-xs text-gray-500">
            Pipeline Events ({events.length})
          </div>
          <div ref={logRef} className="p-3 max-h-64 overflow-y-auto font-mono text-xs space-y-1">
            {events.map((evt, i) => (
              <div key={i} className="text-gray-400">
                <span className="text-indigo-400">[{evt.event}]</span>{" "}
                {JSON.stringify(evt.data ?? {}).slice(0, 200)}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Recent runs table */}
      {runs.length > 0 && (
        <div className="bg-gray-900 border border-gray-800 rounded-lg overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-gray-800 text-xs text-gray-500">
                <th className="text-left px-3 py-2">Run ID</th>
                <th className="text-left px-3 py-2">Status</th>
                <th className="text-left px-3 py-2">Files</th>
                <th className="text-left px-3 py-2">Chunks</th>
                <th className="text-left px-3 py-2">Embedded</th>
                <th className="text-left px-3 py-2">Cached</th>
                <th className="text-left px-3 py-2">Saved</th>
                <th className="text-left px-3 py-2">Started</th>
              </tr>
            </thead>
            <tbody>
              {runs.slice(0, 10).map((r) => {
                const total = r.embeddings_computed + r.embeddings_cached;
                const savedPct = total > 0 ? Math.round((r.embeddings_cached / total) * 100) : 0;
                return (
                <tr key={r.run_id} className="border-b border-gray-800/50">
                  <td className="px-3 py-2 text-gray-400 font-mono text-xs">{r.run_id.slice(0, 8)}</td>
                  <td className="px-3 py-2">
                    <span
                      className={`text-xs px-2 py-0.5 rounded ${
                        r.status === "completed"
                          ? "bg-green-900/30 text-green-400"
                          : r.status === "running"
                          ? "bg-yellow-900/30 text-yellow-400"
                          : "bg-red-900/30 text-red-400"
                      }`}
                    >
                      {r.status}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-gray-300">{r.files_processed}</td>
                  <td className="px-3 py-2 text-gray-300">{r.chunks_created}</td>
                  <td className="px-3 py-2 text-indigo-400">{r.embeddings_computed}</td>
                  <td className="px-3 py-2 text-green-400">{r.embeddings_cached}</td>
                  <td className="px-3 py-2">
                    <span className={`text-xs ${savedPct === 100 ? "text-green-400" : savedPct > 50 ? "text-green-400/70" : "text-gray-400"}`}>
                      {savedPct}%
                    </span>
                  </td>
                  <td className="px-3 py-2 text-gray-500 text-xs">{r.started_at}</td>
                </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
