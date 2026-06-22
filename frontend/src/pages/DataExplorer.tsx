import { useEffect, useState } from "react";
import CodeBlock from "../components/CodeBlock";
import DataTable from "../components/DataTable";
import { fetchChunks, fetchChunkDetail, type Chunk } from "../api";

export default function DataExplorer() {
  const [chunks, setChunks] = useState<Chunk[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [repoFilter, setRepoFilter] = useState("");
  const [langFilter, setLangFilter] = useState("");
  const [selected, setSelected] = useState<(Chunk & { vector_stats?: { dimensions: number; norm: number } }) | null>(null);
  const [loading, setLoading] = useState(false);
  const limit = 25;

  useEffect(() => {
    loadChunks();
  }, [offset, repoFilter, langFilter]);

  function loadChunks() {
    setLoading(true);
    fetchChunks({
      limit,
      offset,
      repo: repoFilter || undefined,
      language: langFilter || undefined,
    })
      .then((r) => {
        setChunks(r.chunks);
        setTotal(r.total);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }

  async function handleSelect(chunk: Chunk) {
    try {
      const detail = await fetchChunkDetail(chunk.chunk_id);
      setSelected(detail);
    } catch {
      setSelected(chunk);
    }
  }

  return (
    <div className="space-y-6">
      <h2 className="text-xl font-semibold">Data Explorer</h2>

      {/* Filters */}
      <div className="flex gap-2 text-xs">
        <input
          type="text"
          value={repoFilter}
          onChange={(e) => { setRepoFilter(e.target.value); setOffset(0); }}
          placeholder="Filter by repo"
          className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-gray-300 w-40"
        />
        <input
          type="text"
          value={langFilter}
          onChange={(e) => { setLangFilter(e.target.value); setOffset(0); }}
          placeholder="Filter by language"
          className="bg-gray-900 border border-gray-700 rounded px-2 py-1 text-gray-300 w-32"
        />
        <span className="text-gray-500 self-center">
          {total} chunks total · Page {Math.floor(offset / limit) + 1}
        </span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Chunk table */}
        <div className="lg:col-span-2">
          <DataTable
            keyField="chunk_id"
            onRowClick={handleSelect}
            columns={[
              { key: "file_path", label: "File", render: (r) => <span className="font-mono text-xs truncate max-w-48 block">{r.file_path}</span> },
              { key: "language", label: "Lang" },
              { key: "start_line", label: "Lines", render: (r) => `${r.start_line}-${r.end_line}` },
              { key: "node_type", label: "Type", render: (r) => r.node_type || "—" },
              { key: "repo_id", label: "Repo", render: (r) => <span className="text-xs truncate max-w-24 block">{r.repo_id}</span> },
            ]}
            rows={chunks}
          />

          {/* Pagination */}
          <div className="flex items-center gap-2 mt-3">
            <button
              onClick={() => setOffset(Math.max(0, offset - limit))}
              disabled={offset === 0}
              className="px-3 py-1 bg-gray-800 text-gray-400 text-xs rounded disabled:opacity-30"
            >
              ← Prev
            </button>
            <button
              onClick={() => setOffset(offset + limit)}
              disabled={offset + limit >= total}
              className="px-3 py-1 bg-gray-800 text-gray-400 text-xs rounded disabled:opacity-30"
            >
              Next →
            </button>
          </div>
        </div>

        {/* Chunk detail panel */}
        <div className="bg-gray-900 border border-gray-800 rounded-lg p-4 max-h-[600px] overflow-y-auto">
          {selected ? (
            <div className="space-y-3">
              <h3 className="text-sm font-medium text-gray-300 truncate">{selected.file_path}</h3>
              <div className="text-xs text-gray-500 space-y-1">
                <p>Chunk ID: <span className="font-mono text-gray-400">{selected.chunk_id}</span></p>
                <p>Repo: {selected.repo_id}</p>
                <p>Language: {selected.language}</p>
                <p>Lines: {selected.start_line}–{selected.end_line}</p>
                {selected.parent_scope && <p>Scope: {selected.parent_scope}</p>}
                {selected.token_count != null && <p>Tokens: {selected.token_count}</p>}
                {selected.content_hash && <p>Hash: <span className="font-mono">{selected.content_hash.slice(0, 12)}…</span></p>}
                {selected.vector_stats && (
                  <p>
                    Embedding: {selected.vector_stats.dimensions} dims · norm {selected.vector_stats.norm.toFixed(4)}
                  </p>
                )}
              </div>
              <CodeBlock code={selected.content} language={selected.language} startLine={selected.start_line} />
            </div>
          ) : (
            <p className="text-gray-600 text-sm">Select a chunk to view details</p>
          )}
        </div>
      </div>
    </div>
  );
}
