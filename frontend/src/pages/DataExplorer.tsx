import { useEffect, useState } from "react";
import CodeBlock from "../components/CodeBlock";
import DataTable from "../components/DataTable";
import MultiSelectDropdown from "../components/MultiSelectDropdown";
import { fetchChunks, fetchChunkDetail, fetchFacets, type Chunk, type ChunkEnrichment } from "../api";

export default function DataExplorer() {
  const [chunks, setChunks] = useState<Chunk[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [repoFilter, setRepoFilter] = useState<string[]>([]);
  const [langFilter, setLangFilter] = useState<string[]>([]);
  const [typeFilter, setTypeFilter] = useState<string[]>([]);
  const [selected, setSelected] = useState<(Chunk & { vector_stats?: { dimensions: number; norm: number }; enrichments?: ChunkEnrichment[] }) | null>(null);
  const [loading, setLoading] = useState(false);

  const [facetRepos, setFacetRepos] = useState<string[]>([]);
  const [facetLanguages, setFacetLanguages] = useState<string[]>([]);
  const [facetNodeTypes, setFacetNodeTypes] = useState<string[]>([]);

  const limit = 25;

  useEffect(() => {
    fetchFacets()
      .then((f) => {
        setFacetRepos(f.repos || []);
        setFacetLanguages(f.languages || []);
        setFacetNodeTypes(f.node_types || []);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadChunks();
  }, [offset, repoFilter, langFilter, typeFilter]);

  function loadChunks() {
    setLoading(true);
    fetchChunks({
      limit,
      offset,
      repo: repoFilter.length > 0 ? repoFilter.join(",") : undefined,
      language: langFilter.length > 0 ? langFilter.join(",") : undefined,
      node_type: typeFilter.length > 0 ? typeFilter.join(",") : undefined,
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
      <div className="flex flex-wrap gap-3 items-end text-xs">
        <MultiSelectDropdown
          label="Repo"
          options={facetRepos}
          selected={repoFilter}
          onChange={(v) => { setRepoFilter(v); setOffset(0); }}
          placeholder="All repos"
        />
        <MultiSelectDropdown
          label="Language"
          options={facetLanguages}
          selected={langFilter}
          onChange={(v) => { setLangFilter(v); setOffset(0); }}
          placeholder="All languages"
        />
        <MultiSelectDropdown
          label="Type"
          options={facetNodeTypes}
          selected={typeFilter}
          onChange={(v) => { setTypeFilter(v); setOffset(0); }}
          placeholder="All types"
        />
        <span className="text-gray-500 self-end pb-1">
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
                {selected.node_type && <p>Type: {selected.node_type}</p>}
                {selected.parent_scope && <p>Scope: {selected.parent_scope}</p>}
                {selected.token_count != null && <p>Tokens: {selected.token_count}</p>}
                {selected.content_hash && <p>Hash: <span className="font-mono">{selected.content_hash.slice(0, 12)}…</span></p>}
                {selected.vector_stats && (
                  <p>
                    Embedding: {selected.vector_stats.dimensions} dims · norm {selected.vector_stats.norm.toFixed(4)}
                  </p>
                )}
              </div>

              {/* Enrichments */}
              {selected.enrichments && selected.enrichments.length > 0 && (
                <div className="border-t border-gray-800 pt-3">
                  <h4 className="text-xs font-medium text-gray-400 uppercase tracking-wide mb-2">Enrichments</h4>
                  <div className="space-y-2">
                    {selected.enrichments.map((e, i) => (
                      <div key={i} className="bg-gray-800 rounded p-2">
                        <div className="flex items-center gap-2 mb-1">
                          <span className="text-[10px] uppercase tracking-wide bg-blue-900/50 text-blue-300 px-1.5 py-0.5 rounded">
                            {e.type}
                          </span>
                          <span className="text-[10px] text-gray-500">{e.field}</span>
                          {e.model && (
                            <span className="text-[10px] text-gray-600 ml-auto">{e.model}</span>
                          )}
                        </div>
                        <p className="text-xs text-gray-300 whitespace-pre-wrap">{e.text}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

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
