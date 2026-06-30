import { useEffect, useState } from "react";
import {
  fetchConfig,
  addRepo,
  removeRepo,
  type PipelineConfigResponse,
  type RepoInfo,
} from "../api";

export default function Settings() {
  const [config, setConfig] = useState<PipelineConfigResponse | null>(null);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [newUrl, setNewUrl] = useState("");
  const [newBranch, setNewBranch] = useState("main");
  const [actionError, setActionError] = useState("");

  useEffect(() => {
    fetchConfig().then(setConfig).catch((e) => setError(e.message));
  }, []);

  async function handleAddRepo(e: React.FormEvent) {
    e.preventDefault();
    setActionError("");
    if (!newUrl.trim()) return;
    try {
      const repo = await addRepo({ url: newUrl.trim(), branch: newBranch.trim() || "main" });
      setConfig((prev) =>
        prev ? { ...prev, repos: [...prev.repos, repo] } : prev
      );
      setNewUrl("");
      setNewBranch("main");
      setAdding(false);
    } catch (err: any) {
      setActionError(err.message);
    }
  }

  async function handleRemoveRepo(repoId: string) {
    setActionError("");
    try {
      await removeRepo(repoId);
      setConfig((prev) =>
        prev ? { ...prev, repos: prev.repos.filter((r) => r.repo_id !== repoId) } : prev
      );
    } catch (err: any) {
      setActionError(err.message);
    }
  }

  if (error) {
    return (
      <div className="space-y-8">
        <h2 className="text-xl font-semibold">Settings</h2>
        <div className="bg-red-900/30 border border-red-700 rounded-lg px-4 py-3 flex items-start gap-3">
          <span className="text-red-400 text-lg leading-none">⚠</span>
          <div>
            <p className="text-red-300 text-sm font-medium">Unable to load configuration</p>
            <p className="text-red-400/80 text-xs mt-0.5">{error}</p>
            <p className="text-gray-400 text-xs mt-2">Make sure the server was started with <code className="bg-gray-800 px-1 rounded">CODESEARCH_CONFIG</code> set to a valid config file.</p>
          </div>
        </div>
      </div>
    );
  }
  if (!config) {
    return <div className="text-gray-400 p-4">Loading...</div>;
  }

  return (
    <div className="space-y-8">
      <h2 className="text-xl font-semibold">Settings</h2>

      {actionError && (
        <div className="bg-red-950 border border-red-800 rounded px-4 py-2 text-red-300 text-sm">
          {actionError}
        </div>
      )}

      {/* Repos Section */}
      <Section title="Repositories" description="Repos indexed by the pipeline">
        <div className="space-y-3">
          {config.repos.map((repo) => (
            <RepoCard
              key={repo.repo_id}
              repo={repo}
              onRemove={() => handleRemoveRepo(repo.repo_id)}
            />
          ))}
        </div>

        {adding ? (
          <form onSubmit={handleAddRepo} className="mt-4 bg-gray-800 border border-gray-700 rounded-lg p-4 space-y-3">
            <div>
              <label className="block text-xs text-gray-400 mb-1">Repository URL</label>
              <input
                type="url"
                value={newUrl}
                onChange={(e) => setNewUrl(e.target.value)}
                placeholder="https://github.com/owner/repo.git"
                className="w-full bg-gray-900 border border-gray-700 rounded px-3 py-2 text-sm text-gray-200 focus:border-indigo-500 focus:outline-none"
                required
                autoFocus
              />
            </div>
            <div>
              <label className="block text-xs text-gray-400 mb-1">Branch</label>
              <input
                type="text"
                value={newBranch}
                onChange={(e) => setNewBranch(e.target.value)}
                placeholder="main"
                className="w-full bg-gray-900 border border-gray-700 rounded px-3 py-2 text-sm text-gray-200 focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div className="flex gap-2">
              <button
                type="submit"
                className="px-4 py-2 bg-indigo-600 text-white text-sm rounded hover:bg-indigo-500 transition-colors"
              >
                Add Repo
              </button>
              <button
                type="button"
                onClick={() => setAdding(false)}
                className="px-4 py-2 bg-gray-700 text-gray-300 text-sm rounded hover:bg-gray-600 transition-colors"
              >
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <button
            onClick={() => setAdding(true)}
            className="mt-4 px-4 py-2 bg-indigo-600/20 text-indigo-300 text-sm rounded border border-indigo-600/40 hover:bg-indigo-600/30 transition-colors"
          >
            + Add Repository
          </button>
        )}
      </Section>

      {/* Pipeline Config Section */}
      <Section title="Chunker" description="How code is split into chunks">
        <ConfigGrid
          items={[
            { label: "Strategy", value: config.chunker.strategy },
            { label: "Max tokens", value: config.chunker.max_chunk_tokens },
            { label: "Min tokens", value: config.chunker.min_chunk_tokens },
            { label: "Overlap tokens", value: config.chunker.overlap_tokens },
          ]}
        />
      </Section>

      <Section title="Embedder" description="Model used for vector embeddings">
        <ConfigGrid
          items={[
            { label: "Model", value: config.embedder.model_id },
            { label: "Batch size", value: config.embedder.batch_size },
            { label: "Rate limit (RPM)", value: config.embedder.rpm },
            { label: "Max retries", value: config.embedder.max_retries },
            { label: "Dimensions", value: config.embedder.dimensions ?? "auto" },
          ]}
        />
      </Section>

      <Section title="Retriever & Ranker" description="Search strategy configuration">
        <ConfigGrid
          items={[
            { label: "Retriever", value: config.retriever.strategy },
            { label: "Ranker", value: config.ranker.strategy },
          ]}
        />
      </Section>

      <Section title="Index" description="Where vectors and chunks are stored">
        <ConfigGrid
          items={[
            { label: "Target", value: config.index.target },
            { label: "DB path", value: config.index.db_path },
            { label: "Metadata DB", value: config.metadata_db },
          ]}
        />
      </Section>

      <Section title="Sync" description="File sync and filtering settings">
        <ConfigGrid
          items={[
            { label: "Repos dir", value: config.sync.repos_dir },
            { label: "Max file size", value: `${(config.sync.max_file_size_bytes / 1024).toFixed(0)} KB` },
          ]}
        />
        <div className="mt-3">
          <span className="text-xs text-gray-400">Exclude patterns:</span>
          <div className="flex flex-wrap gap-1 mt-1">
            {config.sync.exclude_patterns.map((p) => (
              <span key={p} className="px-2 py-0.5 bg-gray-800 border border-gray-700 rounded text-xs text-gray-300">
                {p}
              </span>
            ))}
          </div>
        </div>
      </Section>

      <Section title="Enrichments" description="Content enrichment strategies">
        <div className="space-y-2">
          {config.enrichments.map((e, i) => (
            <div key={i} className="flex items-center gap-3 text-sm">
              <span className={`w-2 h-2 rounded-full ${e.enabled ? "bg-green-500" : "bg-gray-600"}`} />
              <span className="text-gray-200">{e.type}</span>
              <span className="text-gray-500">→</span>
              <span className="text-gray-400">{e.field_name}</span>
              <span className="text-gray-600 text-xs">({e.language})</span>
            </div>
          ))}
        </div>
      </Section>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function Section({ title, description, children }: { title: string; description: string; children: React.ReactNode }) {
  return (
    <section className="bg-gray-900 border border-gray-800 rounded-lg p-5">
      <h3 className="text-sm font-semibold text-gray-200 mb-0.5">{title}</h3>
      <p className="text-xs text-gray-500 mb-4">{description}</p>
      {children}
    </section>
  );
}

function ConfigGrid({ items }: { items: { label: string; value: string | number }[] }) {
  return (
    <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
      {items.map((item) => (
        <div key={item.label}>
          <dt className="text-xs text-gray-500">{item.label}</dt>
          <dd className="text-sm text-gray-200 font-mono mt-0.5">{item.value}</dd>
        </div>
      ))}
    </div>
  );
}

function RepoCard({ repo, onRemove }: { repo: RepoInfo; onRemove: () => void }) {
  return (
    <div className="flex items-center justify-between bg-gray-800 border border-gray-700 rounded-lg px-4 py-3">
      <div className="min-w-0">
        <div className="text-sm font-medium text-gray-200 truncate">{repo.repo_id}</div>
        <div className="text-xs text-gray-500 truncate mt-0.5">
          {repo.url} <span className="text-gray-600">·</span> <span className="text-indigo-400">{repo.branch}</span>
        </div>
      </div>
      <button
        onClick={onRemove}
        className="ml-4 text-xs text-red-400 hover:text-red-300 hover:bg-red-950 px-2 py-1 rounded transition-colors shrink-0"
        title="Remove repo"
      >
        Remove
      </button>
    </div>
  );
}
