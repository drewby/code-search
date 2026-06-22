import { useEffect, useState, useRef } from "react";
import MetricCard from "../components/MetricCard";
import { fetchPipelineRuns, triggerPipeline, type PipelineRun } from "../api";

const STAGES = ["Sync", "Chunk", "Enrich", "Embed", "Index"];

interface PipelineEvent {
  event: string;
  data: Record<string, unknown>;
}

export default function Pipeline() {
  const [runs, setRuns] = useState<PipelineRun[]>([]);
  const [running, setRunning] = useState(false);
  const [events, setEvents] = useState<PipelineEvent[]>([]);
  const [currentStage, setCurrentStage] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);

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
    try {
      const res = await triggerPipeline({ incremental: true });
      if (!res.ok) {
        const err = await res.text();
        setEvents([{ event: "error", data: { message: err } }]);
        setRunning(false);
        return;
      }
      // Stream SSE
      const reader = res.body?.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (reader) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const lines = buf.split("\n");
        buf = lines.pop() || "";
        for (const line of lines) {
          if (line.startsWith("data: ")) {
            try {
              const evt = JSON.parse(line.slice(6));
              setEvents((prev) => [...prev, evt]);
              if (evt.event === "stage_started" || evt.data?.stage) {
                setCurrentStage(evt.data?.stage || evt.event);
              }
            } catch {}
          }
        }
      }
      // Refresh runs list
      fetchPipelineRuns().then((r) => setRuns(r.runs)).catch(() => {});
    } catch (e: any) {
      setEvents([{ event: "error", data: { message: e.message } }]);
    }
    setRunning(false);
  }

  const lastRun = runs[0];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold">Pipeline</h2>
        <button
          onClick={handleRun}
          disabled={running}
          className="px-4 py-2 bg-indigo-600 text-white text-sm rounded hover:bg-indigo-500 disabled:opacity-50 disabled:cursor-not-allowed"
        >
          {running ? "Running…" : "Run Pipeline"}
        </button>
      </div>

      {/* Stages visualization */}
      <div className="flex items-center gap-2 overflow-x-auto py-2">
        {STAGES.map((stage, i) => {
          const isActive = currentStage?.toLowerCase().includes(stage.toLowerCase());
          return (
            <div key={stage} className="flex items-center">
              <div
                className={`px-4 py-2 rounded border text-sm font-medium transition-colors ${
                  isActive
                    ? "bg-indigo-600/30 border-indigo-500 text-indigo-300"
                    : "bg-gray-900 border-gray-700 text-gray-400"
                }`}
              >
                {stage}
              </div>
              {i < STAGES.length - 1 && <span className="text-gray-600 mx-1">→</span>}
            </div>
          );
        })}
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
                {JSON.stringify(evt.data).slice(0, 200)}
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
                <th className="text-left px-3 py-2">Started</th>
              </tr>
            </thead>
            <tbody>
              {runs.slice(0, 10).map((r) => (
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
                  <td className="px-3 py-2 text-gray-500 text-xs">{r.started_at}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
