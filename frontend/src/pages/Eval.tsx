import { useEffect, useState } from "react";
import MetricCard from "../components/MetricCard";
import TrendChart from "../components/TrendChart";
import DataTable from "../components/DataTable";
import { fetchEvalResults, triggerEval, type EvalRun } from "../api";

export default function Eval() {
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [selectedRun, setSelectedRun] = useState<EvalRun | null>(null);

  useEffect(() => {
    loadRuns();
  }, []);

  function loadRuns() {
    fetchEvalResults(50).then((r) => setRuns(r.results)).catch((e) => setError(e.message));
  }

  async function handleRunEval() {
    setLoading(true);
    setError("");
    try {
      await triggerEval();
      loadRuns();
    } catch (e: any) {
      setError(e.message);
    }
    setLoading(false);
  }

  const completedRuns = runs.filter((r) => r.status === "completed" && r.metrics.mrr != null);

  const trendData = completedRuns
    .slice(0, 20)
    .reverse()
    .map((r, i) => ({
      label: `#${i + 1}`,
      mrr: r.metrics.mrr,
      ndcg5: r.metrics.ndcg_at_5,
      ndcg10: r.metrics.ndcg_at_10,
      recall10: r.metrics.recall_at_10,
      precision10: r.metrics.precision_at_10,
    }));

  const latestRun = completedRuns[0];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold">Evaluation</h2>
        <button
          onClick={handleRunEval}
          disabled={loading}
          className="px-4 py-2 bg-indigo-600 text-white text-sm rounded hover:bg-indigo-500 disabled:opacity-50"
        >
          {loading ? "Running…" : "Run Eval"}
        </button>
      </div>

      {error && <p className="text-red-400 text-sm">{error}</p>}

      {/* Latest metrics */}
      {latestRun && (
        <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
          <MetricCard label="MRR" value={latestRun.metrics.mrr?.toFixed(4) ?? "—"} />
          <MetricCard label="NDCG@5" value={latestRun.metrics.ndcg_at_5?.toFixed(4) ?? "—"} />
          <MetricCard label="NDCG@10" value={latestRun.metrics.ndcg_at_10?.toFixed(4) ?? "—"} />
          <MetricCard label="Recall@10" value={latestRun.metrics.recall_at_10?.toFixed(4) ?? "—"} />
          <MetricCard label="Precision@10" value={latestRun.metrics.precision_at_10?.toFixed(4) ?? "—"} />
        </div>
      )}

      {/* Trend charts */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
          <h3 className="text-sm font-medium text-gray-400 mb-3">MRR & NDCG Trend</h3>
          <TrendChart
            data={trendData}
            lines={[
              { key: "mrr", color: "#818cf8", label: "MRR" },
              { key: "ndcg10", color: "#34d399", label: "NDCG@10" },
              { key: "ndcg5", color: "#fbbf24", label: "NDCG@5" },
            ]}
          />
        </div>
        <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
          <h3 className="text-sm font-medium text-gray-400 mb-3">Recall & Precision Trend</h3>
          <TrendChart
            data={trendData}
            lines={[
              { key: "recall10", color: "#f472b6", label: "Recall@10" },
              { key: "precision10", color: "#60a5fa", label: "Precision@10" },
            ]}
          />
        </div>
      </div>

      {/* Per-category breakdown for selected run */}
      {selectedRun?.per_query_type && (
        <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
          <h3 className="text-sm font-medium text-gray-400 mb-3">
            Per-Category Breakdown (Run {selectedRun.run_id.slice(0, 8)})
          </h3>
          <div className="grid grid-cols-3 gap-3">
            {Object.entries(selectedRun.per_query_type).map(([cat, metrics]: [string, any]) => (
              <div key={cat} className="border border-gray-800 rounded p-3">
                <p className="text-xs text-gray-500 uppercase mb-1">{cat}</p>
                <p className="text-sm text-gray-300">
                  MRR: {metrics?.mrr?.toFixed(3) ?? "—"} · NDCG@10: {metrics?.ndcg_at_10?.toFixed(3) ?? "—"}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Historical runs table */}
      <DataTable
        keyField="run_id"
        onRowClick={(r) => setSelectedRun(r)}
        columns={[
          { key: "run_id", label: "Run", render: (r) => <span className="font-mono text-xs">{r.run_id.slice(0, 8)}</span> },
          {
            key: "status",
            label: "Status",
            render: (r) => (
              <span
                className={`text-xs px-2 py-0.5 rounded ${
                  r.status === "completed" ? "bg-green-900/30 text-green-400" : "bg-red-900/30 text-red-400"
                }`}
              >
                {r.status}
              </span>
            ),
          },
          { key: "mrr", label: "MRR", render: (r) => r.metrics.mrr?.toFixed(4) ?? "—" },
          { key: "ndcg10", label: "NDCG@10", render: (r) => r.metrics.ndcg_at_10?.toFixed(4) ?? "—" },
          { key: "recall10", label: "Recall@10", render: (r) => r.metrics.recall_at_10?.toFixed(4) ?? "—" },
          { key: "created_at", label: "Date", render: (r) => <span className="text-xs text-gray-500">{r.created_at}</span> },
        ]}
        rows={runs}
      />
    </div>
  );
}
