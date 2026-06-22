import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import MetricCard from "../components/MetricCard";
import TrendChart from "../components/TrendChart";
import { fetchStats, fetchEvalResults, type Stats, type EvalRun } from "../api";

export default function Dashboard() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [evalRuns, setEvalRuns] = useState<EvalRun[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchStats().then(setStats).catch((e) => setError(e.message));
    fetchEvalResults(10).then((r) => setEvalRuns(r.results)).catch(() => {});
  }, []);

  const trendData = evalRuns
    .filter((r) => r.status === "completed" && r.metrics.mrr != null)
    .slice(0, 10)
    .reverse()
    .map((r, i) => ({
      label: `#${i + 1}`,
      mrr: r.metrics.mrr,
      ndcg10: r.metrics.ndcg_at_10,
    }));

  return (
    <div className="space-y-6">
      <h2 className="text-xl font-semibold">Dashboard</h2>

      {error && <p className="text-red-400 text-sm">{error}</p>}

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
        <h3 className="text-sm font-medium text-gray-400 mb-3">Eval Trend (recent runs)</h3>
        <TrendChart
          data={trendData}
          lines={[
            { key: "mrr", color: "#818cf8", label: "MRR" },
            { key: "ndcg10", color: "#34d399", label: "NDCG@10" },
          ]}
          height={180}
        />
      </div>
    </div>
  );
}
