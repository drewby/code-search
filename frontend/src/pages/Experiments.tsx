import { useEffect, useState } from "react";
import { fetchExperiments, type Experiment } from "../api";
import {
  LineChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";

export default function Experiments() {
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [selected, setSelected] = useState<Experiment | null>(null);

  useEffect(() => {
    fetchExperiments(50).then((r) => setExperiments(r.experiments)).catch(() => {});
  }, []);

  // Build metric trend data from completed experiments (oldest first)
  const trendData = experiments
    .filter((e) => e.status === "completed" && e.metrics)
    .reverse()
    .map((e) => ({
      name: e.name.length > 20 ? e.name.slice(0, 18) + "…" : e.name,
      mrr: e.metrics?.mrr ? +(e.metrics.mrr * 100).toFixed(1) : null,
      "ndcg@10": e.metrics?.ndcg_at_10 ? +(e.metrics.ndcg_at_10 * 100).toFixed(1) : null,
      "recall@10": e.metrics?.recall_at_10 ? +(e.metrics.recall_at_10 * 100).toFixed(1) : null,
    }));

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold">Experiments</h2>
        <span className="text-xs text-gray-500">
          {experiments.length} experiments recorded
        </span>
      </div>

      {/* Metric Trends Chart */}
      {trendData.length >= 2 && (
        <div className="bg-gray-900 border border-gray-800 rounded-lg p-4">
          <h3 className="text-sm font-medium text-gray-300 mb-3">Metric Trends Across Experiments</h3>
          <ResponsiveContainer width="100%" height={240}>
            <LineChart data={trendData} margin={{ top: 5, right: 20, bottom: 5, left: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#374151" />
              <XAxis dataKey="name" tick={{ fill: "#9ca3af", fontSize: 10 }} angle={-15} textAnchor="end" height={50} />
              <YAxis tick={{ fill: "#9ca3af", fontSize: 11 }} domain={[0, "auto"]} unit="%" />
              <Tooltip
                contentStyle={{ backgroundColor: "#1f2937", border: "1px solid #374151", borderRadius: "8px" }}
                labelStyle={{ color: "#e5e7eb" }}
              />
              <Legend wrapperStyle={{ fontSize: "11px" }} />
              <Line type="monotone" dataKey="mrr" stroke="#818cf8" strokeWidth={2} dot={{ r: 4 }} name="MRR" />
              <Line type="monotone" dataKey="ndcg@10" stroke="#34d399" strokeWidth={2} dot={{ r: 4 }} name="NDCG@10" />
              <Line type="monotone" dataKey="recall@10" stroke="#fbbf24" strokeWidth={2} dot={{ r: 4 }} name="Recall@10" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {/* Experiment Cards */}
      <div className="space-y-3">
        {experiments.length === 0 && (
          <div className="text-center text-gray-500 py-8">
            No experiments recorded yet. Run experiments via CLI to see them here.
          </div>
        )}
        {experiments.map((exp) => (
          <div
            key={exp.experiment_id}
            className={`bg-gray-900 border rounded-lg p-4 cursor-pointer transition-colors ${
              selected?.experiment_id === exp.experiment_id
                ? "border-indigo-500"
                : "border-gray-800 hover:border-gray-700"
            }`}
            onClick={() => setSelected(selected?.experiment_id === exp.experiment_id ? null : exp)}
          >
            {/* Header */}
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <span className={`text-xs px-2 py-0.5 rounded font-medium ${
                  exp.status === "completed"
                    ? "bg-green-900/30 text-green-400"
                    : exp.status === "failed"
                    ? "bg-red-900/30 text-red-400"
                    : "bg-yellow-900/30 text-yellow-400"
                }`}>
                  {exp.status}
                </span>
                <h3 className="text-sm font-medium text-gray-200">{exp.name}</h3>
              </div>
              <span className="text-[10px] text-gray-600">{exp.created_at}</span>
            </div>

            {/* Hypothesis */}
            <p className="text-xs text-gray-400 mb-2">
              <span className="text-gray-500 font-medium">Hypothesis:</span> {exp.hypothesis}
            </p>

            {/* Metrics summary (inline) */}
            {exp.metrics && (
              <div className="flex gap-4 text-xs">
                <MetricDelta label="MRR" value={exp.metrics.mrr} baseline={exp.baseline_metrics?.mrr} />
                <MetricDelta label="NDCG@10" value={exp.metrics.ndcg_at_10} baseline={exp.baseline_metrics?.ndcg_at_10} />
                <MetricDelta label="Recall@10" value={exp.metrics.recall_at_10} baseline={exp.baseline_metrics?.recall_at_10} />
              </div>
            )}

            {/* Expanded details */}
            {selected?.experiment_id === exp.experiment_id && (
              <div className="mt-3 pt-3 border-t border-gray-800 space-y-2">
                <div>
                  <span className="text-[10px] text-gray-500 uppercase font-medium">Changes Made</span>
                  <p className="text-xs text-gray-300 mt-0.5 whitespace-pre-wrap">{exp.changes}</p>
                </div>

                {exp.outcome && (
                  <div>
                    <span className="text-[10px] text-gray-500 uppercase font-medium">Outcome</span>
                    <p className="text-xs text-gray-300 mt-0.5 whitespace-pre-wrap">{exp.outcome}</p>
                  </div>
                )}

                <div>
                  <span className="text-[10px] text-gray-500 uppercase font-medium">Config</span>
                  <pre className="text-[10px] text-gray-500 mt-0.5 bg-gray-950 rounded p-2 overflow-x-auto">
                    {JSON.stringify(exp.config, null, 2)}
                  </pre>
                </div>

                {exp.metrics && (
                  <div>
                    <span className="text-[10px] text-gray-500 uppercase font-medium">Full Metrics</span>
                    <div className="grid grid-cols-3 md:grid-cols-6 gap-2 mt-1">
                      {Object.entries(exp.metrics).map(([k, v]) => (
                        <div key={k} className="text-center bg-gray-950 rounded p-1.5">
                          <div className="text-xs font-medium text-gray-300">
                            {typeof v === "number" ? (v * 100).toFixed(1) + "%" : "—"}
                          </div>
                          <div className="text-[9px] text-gray-600">{k}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function MetricDelta({ label, value, baseline }: { label: string; value?: number; baseline?: number }) {
  if (value == null) return null;
  const pct = (value * 100).toFixed(1);
  let delta: string | null = null;
  let deltaColor = "text-gray-500";

  if (baseline != null && baseline > 0) {
    const diff = ((value - baseline) / baseline) * 100;
    delta = (diff >= 0 ? "+" : "") + diff.toFixed(1) + "%";
    deltaColor = diff > 0 ? "text-green-400" : diff < 0 ? "text-red-400" : "text-gray-500";
  }

  return (
    <div className="flex items-center gap-1">
      <span className="text-gray-500">{label}:</span>
      <span className="text-gray-300 font-medium">{pct}%</span>
      {delta && <span className={`text-[10px] ${deltaColor}`}>({delta})</span>}
    </div>
  );
}
