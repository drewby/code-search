import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import MetricCard from "../components/MetricCard";
import TrendChart from "../components/TrendChart";
import { fetchStats, fetchExperiments, fetchPipelineRuns, type Stats, type Experiment, type PipelineRun } from "../api";

export default function Dashboard() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [runs, setRuns] = useState<PipelineRun[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchStats().then(setStats).catch((e) => setError(e.message));
    fetchExperiments(10).then((r) => setExperiments(r.experiments)).catch(() => {});
    fetchPipelineRuns().then((r) => setRuns(r.runs)).catch(() => {});
  }, []);

  const trendData = experiments
    .filter((e) => e.status === "completed" && e.metrics?.mrr != null)
    .reverse()
    .map((e) => ({
      label: e.name.length > 15 ? e.name.slice(0, 13) + "…" : e.name,
      mrr: e.metrics!.mrr,
      ndcg10: e.metrics!.ndcg_at_10,
      recall10: e.metrics!.recall_at_10,
    }));

  return (
    <div className="space-y-6">
      <h2 className="text-xl font-semibold">Dashboard</h2>

      {error && (
        <div className="bg-red-900/30 border border-red-700 rounded-lg px-4 py-3 flex items-start gap-3">
          <span className="text-red-400 text-lg leading-none">⚠</span>
          <div>
            <p className="text-red-300 text-sm font-medium">Failed to load dashboard data</p>
            <p className="text-red-400/80 text-xs mt-0.5">{error}</p>
          </div>
        </div>
      )}

      {/* Quick stats */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <MetricCard label="Repos Indexed" value={stats?.repos ?? "—"} />
        <MetricCard label="Cached Embeddings" value={stats?.chunk_cache ?? "—"} />
        <MetricCard label="Pipeline Runs" value={stats?.indexing_runs ?? "—"} />
        <MetricCard label="Eval Runs" value={stats?.eval_runs ?? "—"} />
      </div>

      {/* Quick links */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          { to: "/search", label: "Run a Search" },
          { to: "/pipeline", label: "Pipeline Status" },
          { to: "/eval", label: "Run Evaluation" },
          { to: "/data", label: "Browse Chunks" },
        ].map((l) => (
          <Link
            key={l.to}
            to={l.to}
            className="block bg-gray-900 border border-gray-800 rounded px-4 py-3 text-sm text-indigo-400 hover:bg-gray-800 transition-colors"
          >
            {l.label} →
          </Link>
        ))}
      </div>

      {/* Eval trend */}
      <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
        <h3 className="text-sm font-medium text-gray-400 mb-3">Eval Trend (experiments)</h3>
        <TrendChart
          data={trendData}
          lines={[
            { key: "mrr", color: "#818cf8", label: "MRR" },
            { key: "ndcg10", color: "#34d399", label: "NDCG@10" },
            { key: "recall10", color: "#fbbf24", label: "Recall@10" },
          ]}
          height={180}
        />
      </div>

      {/* Recent pipeline runs */}
      {runs.length > 0 && (
        <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-medium text-gray-400">Recent Pipeline Runs</h3>
            <Link to="/pipeline" className="text-xs text-indigo-400 hover:text-indigo-300">View all →</Link>
          </div>
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-gray-500 text-xs uppercase tracking-wider">
                <th className="pb-2">Run ID</th>
                <th className="pb-2">Status</th>
                <th className="pb-2">Files</th>
                <th className="pb-2">Chunks</th>
                <th className="pb-2">Embedded</th>
                <th className="pb-2">Cached</th>
                <th className="pb-2">Started</th>
              </tr>
            </thead>
            <tbody className="text-gray-300">
              {runs.slice(0, 5).map((r) => (
                <tr key={r.run_id} className="border-t border-gray-800">
                  <td className="py-2 font-mono text-xs">{r.run_id.slice(0, 8)}</td>
                  <td className="py-2">
                    <span className={`text-xs px-1.5 py-0.5 rounded ${
                      r.status === "completed" ? "bg-green-900/50 text-green-400" :
                      r.status === "failed" ? "bg-red-900/50 text-red-400" :
                      "bg-yellow-900/50 text-yellow-400"
                    }`}>{r.status}</span>
                  </td>
                  <td className="py-2">{r.files_processed}</td>
                  <td className="py-2">{r.chunks_created}</td>
                  <td className="py-2 text-indigo-400">{r.embeddings_computed}</td>
                  <td className="py-2 text-gray-500">{r.embeddings_cached}</td>
                  <td className="py-2 text-xs text-gray-500">{new Date(r.started_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
