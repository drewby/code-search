import { useState } from "react";
import InfoTooltip from "../components/InfoTooltip";
import { METRIC_DEFINITIONS, RETRIEVAL_DEFINITIONS, PIPELINE_STAGES, EMBEDDING_INFO } from "../lib/definitions";

const TABS = [
  { id: "overview", label: "Overview", icon: "🏗️" },
  { id: "architecture", label: "Architecture", icon: "🔧" },
  { id: "chunking", label: "Chunking", icon: "🌳" },
  { id: "embeddings", label: "Embeddings", icon: "🧮" },
  { id: "retrieval", label: "Retrieval", icon: "🔍" },
  { id: "evaluation", label: "Evaluation", icon: "📊" },
  { id: "azure", label: "Azure Platform", icon: "☁️" },
  { id: "operations", label: "Operations", icon: "⚙️" },
  { id: "glossary", label: "Glossary", icon: "📖" },
];

export default function Learn() {
  const [activeTab, setActiveTab] = useState("overview");

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold">Learn</h2>
        <p className="text-sm text-gray-500 mt-1">
          Interactive guide to building hosted code search at scale — from architecture to Azure deployment.
        </p>
      </div>

      {/* Tab navigation */}
      <div className="flex flex-wrap gap-1 border-b border-gray-800 pb-2">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            className={`px-3 py-1.5 text-xs rounded-t transition-colors ${
              activeTab === tab.id
                ? "bg-gray-800 text-indigo-300 border border-gray-700 border-b-0"
                : "text-gray-500 hover:text-gray-300 hover:bg-gray-900"
            }`}
          >
            <span className="mr-1">{tab.icon}</span>
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab content */}
      <div className="animate-in fade-in duration-200">
        {activeTab === "overview" && <OverviewSection />}
        {activeTab === "architecture" && <ArchitectureSection />}
        {activeTab === "chunking" && <ChunkingSection />}
        {activeTab === "embeddings" && <EmbeddingsSection />}
        {activeTab === "retrieval" && <RetrievalSection />}
        {activeTab === "evaluation" && <EvaluationSection />}
        {activeTab === "azure" && <AzureSection />}
        {activeTab === "operations" && <OperationsSection />}
        {activeTab === "glossary" && <GlossarySection />}
      </div>
    </div>
  );
}

// ---------- SECTION COMPONENTS ----------

function SectionHero({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div className="pb-4 border-b border-gray-800 mb-6">
      <h3 className="text-lg font-semibold text-gray-100">{title}</h3>
      <p className="text-sm text-gray-400 mt-1">{subtitle}</p>
    </div>
  );
}

function Card({ icon, title, children, accent }: { icon: string; title: string; children: React.ReactNode; accent?: string }) {
  return (
    <div className={`bg-gray-900 border rounded-lg p-4 ${accent === "azure" ? "border-blue-500/30" : "border-gray-800"}`}>
      <div className="flex items-center gap-2 mb-2">
        <span className="text-lg">{icon}</span>
        <h4 className="text-sm font-semibold text-gray-200">{title}</h4>
      </div>
      <div className="text-xs text-gray-400 leading-relaxed">{children}</div>
    </div>
  );
}

function Stat({ value, label }: { value: string; label?: string }) {
  return (
    <span className="inline-block bg-emerald-500/10 text-emerald-400 text-[11px] font-mono font-medium px-1.5 py-0.5 rounded">
      {value}
    </span>
  );
}

function Takeaway({ children, azure }: { children: React.ReactNode; azure?: boolean }) {
  return (
    <div className={`border-l-3 rounded-r-lg p-3 my-4 ${
      azure
        ? "bg-blue-500/5 border-l-blue-400"
        : "bg-emerald-500/5 border-l-emerald-400"
    }`}>
      <p className="text-xs text-gray-300 leading-relaxed">{children}</p>
    </div>
  );
}

function CodeBlock({ children }: { children: string }) {
  return (
    <pre className="bg-gray-950 border border-gray-800 rounded-lg p-3 my-3 overflow-x-auto text-[11px] font-mono text-gray-400 leading-relaxed">
      {children}
    </pre>
  );
}

// ---------- OVERVIEW ----------
function OverviewSection() {
  return (
    <div className="space-y-6">
      <SectionHero
        title="Building Hosted Code Search at Scale"
        subtitle="An interactive guide to scaling semantic code search to thousands of repositories and tens of millions of lines of code."
      />

      <p className="text-sm text-gray-400">
        Developers spend <strong className="text-gray-200">~60% of their time reading and understanding code</strong>, not writing it.
        As codebases grow beyond what a single IDE can index, teams need a centralized search platform that combines
        keyword precision with semantic understanding.
      </p>
      <p className="text-sm text-gray-400">
        Every production code search system — Sourcegraph, GitHub Blackbird, Greptile, Augment Code — has converged
        on the same hybrid architecture. This guide covers that architecture and how to deploy it on Azure.
      </p>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">The Three Pillars</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="🔍" title="Hybrid Retrieval">
          Combine lexical search (exact identifiers, regex) with semantic vector search (conceptual similarity)
          and merge via Reciprocal Rank Fusion. Neither alone is sufficient.
        </Card>
        <Card icon="🧩" title="Intelligent Chunking">
          Parse code with tree-sitter into AST-aware chunks at function-level granularity.
          Attach rich metadata — file path, scope, imports. This is the retrieval unit.
        </Card>
        <Card icon="⚡" title="Incremental Indexing">
          Git-diff delta processing with chunk-hash embedding reuse. Only changed chunks need re-embedding.
          A typical commit costs fractions of a cent.
        </Card>
      </div>

      <Takeaway>
        <strong className="text-emerald-400">Scale context:</strong> 100M LOC → ~2M function-level chunks → ~8 GB embeddings at 1024-dim.
        Initial embedding cost under $10. Monthly incremental $1–10. Total platform $400–1,100/month at 1,000 repos.
      </Takeaway>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">What Shifts at Scale</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="👥" title="Multi-Tenancy">
          Strict isolation. Pre-retrieval permission filtering. Tenant-scoped indices. Access control synced from code hosts.
        </Card>
        <Card icon="📊" title="Measurable Quality">
          MRR, NDCG, recall metrics and evaluation datasets. Shadow indexing and A/B tests replace "feels better."
        </Card>
        <Card icon="☁️" title="Cloud-Native Infrastructure">
          Managed queues, auto-scaling compute, vector databases with SLAs. Azure provides all the blocks.
        </Card>
      </div>
    </div>
  );
}

// ---------- ARCHITECTURE ----------
function ArchitectureSection() {
  return (
    <div className="space-y-6">
      <SectionHero
        title="The Production Architecture"
        subtitle="Every production system converges on the same pipeline."
      />

      <h4 className="text-sm font-semibold text-gray-200 mb-3">The Canonical Pipeline</h4>
      <div className="flex flex-wrap items-center gap-2 py-3">
        {["🔔 Webhook", "📨 Queue", "🌳 Chunker", "🧮 Embed", "🗄️ Vector DB", "🔍 Hybrid", "🏆 Rerank"].map((step, i, arr) => (
          <span key={step} className="flex items-center gap-2">
            <span className="bg-gray-900 border border-gray-700 rounded-lg px-3 py-2 text-xs font-medium text-gray-300">
              {step}
            </span>
            {i < arr.length - 1 && <span className="text-gray-600">→</span>}
          </span>
        ))}
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Sourcegraph's Four Parallel Retrievers</h4>
      <p className="text-xs text-gray-400 mb-3">The gold standard for mature retrieval — four strategies in parallel, merged via RRF:</p>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <Card icon="🔤" title="Zoekt — Trigram Search">Fast trigram-indexed keyword/regex. Open source. Exact identifier lookups.</Card>
        <Card icon="🧲" title="Dense Embedding Retrieval">ANN over code chunk embeddings. Conceptual similarity.</Card>
        <Card icon="🕸️" title="SCIP Graph Traversal">Dependency graph — callers, callees, types. Structural relationships.</Card>
        <Card icon="✏️" title="Local Editor Context">Open files, edits, cursor. Zero-latency active-context bias.</Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Vector Database Comparison</h4>
      <div className="overflow-x-auto border border-gray-800 rounded-lg">
        <table className="w-full text-xs">
          <thead className="bg-gray-900">
            <tr className="border-b border-gray-800">
              <th className="text-left px-3 py-2 text-gray-400">Database</th>
              <th className="text-left px-3 py-2 text-gray-400">Multi-Tenancy</th>
              <th className="text-left px-3 py-2 text-gray-400">Hybrid Search</th>
              <th className="text-left px-3 py-2 text-gray-400">Best For</th>
            </tr>
          </thead>
          <tbody>
            {[
              ["Azure AI Search", "Index-per-tenant / filters", "Native BM25+vector+RRF", "Azure-native default"],
              ["Cosmos DB vCore", "Partition keys", "App-level", "Already on Cosmos"],
              ["PG Flexible + pgvector", "Row-level security", "Requires extension", "Postgres shops"],
              ["Qdrant (rec'd)", "Payload filtering", "Native BM25+vector", "Default non-Azure"],
              ["Weaviate", "Per-tenant shards", "Native BM25+vector", "SaaS, many tenants"],
              ["Milvus", "Partitions", "Sparse+dense", "Billion-scale"],
            ].map(([db, mt, hs, bf]) => (
              <tr key={db} className="border-b border-gray-800/50">
                <td className="px-3 py-2 text-gray-300 font-medium">{db}</td>
                <td className="px-3 py-2 text-gray-400">{mt}</td>
                <td className="px-3 py-2 text-gray-400">{hs}</td>
                <td className="px-3 py-2 text-gray-500">{bf}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <Takeaway>
        <strong className="text-emerald-400">Storage is modest.</strong> 100M LOC → ~16 GB with HNSW.
        Fits on a single node. Don't over-engineer before proving the pipeline.
      </Takeaway>
    </div>
  );
}

// ---------- CHUNKING ----------
function ChunkingSection() {
  return (
    <div className="space-y-6">
      <SectionHero
        title="Code Chunking Strategies"
        subtitle="How you split code is at least as important as which embedding model you use."
      />

      <h4 className="text-sm font-semibold text-gray-200 mb-3">Why AST-Aware Chunking Wins</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="🎯" title="Function-Level = Sweet Spot">
          One function per chunk. File-level drops similarity <Stat value="0.768→0.739" />. Line-level loses context.
        </Card>
        <Card icon="📏" title="Size-Constrained Merging">
          Merge tiny siblings to ~500–1000 tokens. Split oversized nodes recursively.
        </Card>
        <Card icon="🏷️" title="Rich Metadata">
          File path, scope chain, parent class, imports. Powers filtering without embedding cost.
        </Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">The Algorithm</h4>
      <CodeBlock>{`for each file in workspace:
    parse(file) → AST              // tree-sitter, 100+ languages
    walk(AST.top_level_nodes):
      if node.tokens < MIN_SIZE:     // merge small siblings
        merge_with_next(node)
      elif node.tokens > MAX_SIZE:   // split large nodes
        split_recursively(node)
      else:
        emit_chunk(node, metadata={path, scope, imports})
    hash(each_chunk.text) → chunk_hash  // for embedding reuse`}</CodeBlock>

      <Takeaway>
        <strong className="text-emerald-400">Greptile's insight:</strong> Embedding NL <em>descriptions</em> of code yields{" "}
        <Stat value="+12%" /> similarity vs. raw code (0.815 vs 0.728). Bridges the query/code vocabulary gap.
      </Takeaway>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Multi-Scale Indexing</h4>
      <p className="text-xs text-gray-400">
        AI21 Labs: indexing at multiple chunk sizes + RRF fusion improves retrieval by <Stat value="1–37%" />.
        Trades 3x storage for significantly better results.
      </p>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Try It</h4>
      <p className="text-xs text-gray-400">
        Go to the <a href="/pipeline" className="text-indigo-400 hover:underline">Pipeline page</a> and experiment with the
        chunking strategy, token sizes, and enrichment settings. Run with <code className="text-indigo-300">tree_sitter_function</code> first,
        then try <code className="text-indigo-300">fixed_size</code> — compare chunk counts and eval scores.
      </p>
    </div>
  );
}

// ---------- EMBEDDINGS ----------
function EmbeddingsSection() {
  return (
    <div className="space-y-6">
      <SectionHero
        title="Embedding Models for Code"
        subtitle="Model choice is the single highest-leverage decision. The gap between leaders and generic models is enormous."
      />

      <h4 className="text-sm font-semibold text-gray-200 mb-3">Model Comparison</h4>
      <div className="overflow-x-auto border border-gray-800 rounded-lg">
        <table className="w-full text-xs">
          <thead className="bg-gray-900">
            <tr className="border-b border-gray-800">
              <th className="text-left px-3 py-2 text-gray-400">Model</th>
              <th className="text-left px-3 py-2 text-gray-400">NDCG@10</th>
              <th className="text-left px-3 py-2 text-gray-400">Dims</th>
              <th className="text-left px-3 py-2 text-gray-400">Context</th>
              <th className="text-left px-3 py-2 text-gray-400">Hosting</th>
              <th className="text-left px-3 py-2 text-gray-400">Cost</th>
            </tr>
          </thead>
          <tbody>
            {[
              ["Voyage Code 3 ★", "92.3%", "1024", "32K", "Direct API", "~$0.22/M"],
              ["Voyage 3.5", "Strong", "1024", "32K", "Azure Foundry", "~$0.22/M"],
              ["Cohere Embed v4", "Strong", "1024", "128K", "Azure Foundry", "~$0.10/M"],
              ["OpenAI v3-large", "78.5%", "3072", "8K", "Azure Foundry", "~$0.13/M"],
              ["Jina Code 0.5B", "Good", "1024", "8K", "TEI compute", "GPU"],
              ["Qwen3 Embed 8B", "Strong", "4096", "32K", "TEI compute", "GPU"],
              ["BGE-M3", "Good", "1024", "8K", "TEI compute", "GPU"],
              ["Nomic Embed Code", "81.7%", "768", "8K", "Self-host", "GPU"],
            ].map(([model, ndcg, dims, ctx, host, cost]) => (
              <tr key={model} className="border-b border-gray-800/50">
                <td className="px-3 py-2 text-gray-300 font-medium">{model}</td>
                <td className="px-3 py-2 text-gray-400">{ndcg}</td>
                <td className="px-3 py-2 text-gray-400">{dims}</td>
                <td className="px-3 py-2 text-gray-400">{ctx}</td>
                <td className="px-3 py-2 text-gray-500">{host}</td>
                <td className="px-3 py-2 text-gray-500">{cost}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <Takeaway>
        <strong className="text-emerald-400">The gap:</strong> Voyage Code 3 binary 256-dim outperforms OpenAI v3-large
        float 3072-dim by <Stat value="4.81%" /> at <strong className="text-gray-200">1/384th storage</strong>.
      </Takeaway>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Avoid These</h4>
      <ul className="text-xs text-gray-400 space-y-1 list-disc list-inside">
        <li><strong className="text-gray-300">CodeBERT/GraphCodeBERT</strong> — 512-token limit, legacy</li>
        <li><strong className="text-gray-300">StarCoder embeddings</strong> — similarity collapse</li>
        <li><strong className="text-gray-300">ada-002</strong> — superseded</li>
        <li><strong className="text-gray-300">Sentence-transformers</strong> — 512-token limits, legacy quality</li>
      </ul>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Practical Path</h4>
      <p className="text-xs text-gray-400">
        Start with <strong className="text-gray-200">OpenAI v3-large</strong> (simplest integration).
        Shadow-test <strong className="text-gray-200">Voyage 3.5</strong> and <strong className="text-gray-200">Jina Code 0.5B</strong>.
        For best quality, call <strong className="text-gray-200">Voyage Code 3</strong> directly alongside Azure.
        <strong className="text-gray-200"> BGE-M3</strong>'s sparse output can replace a standalone BM25 index.
      </p>
    </div>
  );
}

// ---------- RETRIEVAL ----------
function RetrievalSection() {
  return (
    <div className="space-y-6">
      <SectionHero
        title="Hybrid Retrieval & Ranking"
        subtitle="No single method suffices. Hybrid + RRF delivers +22% NDCG@5 and +40% recall@10 over vector-only."
      />

      <h4 className="text-sm font-semibold text-gray-200 mb-3">Why Hybrid Is Non-Negotiable</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="🔤" title="Lexical Excels At">
          Exact identifiers, import paths, error messages, rare tokens, regex.
        </Card>
        <Card icon="🧠" title="Semantic Excels At">
          Conceptual queries, cross-language search, finding code by behavior.
        </Card>
        <Card icon="⚡" title="Combined with RRF">
          score = Σ 1/(60+rank). No tuning. Consistent gains across query types.
        </Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Two-Stage Architecture</h4>
      <CodeBlock>{`// Stage 1: Wide recall
lexical  = bm25.search(query, top=100)
semantic = vector_db.search(embed(query), top=100)
fused    = RRF(lexical, semantic, k=60)

// Stage 2: Precise ranking
reranked = cross_encoder.rank(query, fused[:50])
return reranked[:10]`}</CodeBlock>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Incremental Indexing</h4>
      <div className="space-y-2">
        {[
          ["Delta detection", "Store last indexed SHA. git diff --name-status old..new. Process only changed files."],
          ["Chunk-level embedding reuse", "Hash each chunk. Compare against cache. Only re-embed changed chunks. Saves >99% of API calls per commit."],
          ["Idempotent upserts", "ID = SHA256(repo+branch+path+chunk_idx+model_ver). Duplicate processing overwrites safely."],
          ["Branch-aware indexing", "Index main + configurable branches. Copy-on-write overlays. Force pushes trigger branch-only rebuild."],
        ].map(([title, desc]) => (
          <div key={title} className="bg-gray-900 border border-gray-800 rounded-lg p-3">
            <p className="text-xs font-medium text-gray-300">{title}</p>
            <p className="text-[11px] text-gray-500 mt-1">{desc}</p>
          </div>
        ))}
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Try It</h4>
      <p className="text-xs text-gray-400">
        Go to the <a href="/search" className="text-indigo-400 hover:underline">Search page</a> — switch between
        Hybrid RRF, Vector Only, and BM25 Only to see how results differ. Use Compare mode to see side-by-side.
        Then run <a href="/eval" className="text-indigo-400 hover:underline">evaluations</a> with each strategy to measure the difference.
      </p>
    </div>
  );
}

// ---------- EVALUATION ----------
function EvaluationSection() {
  return (
    <div className="space-y-6">
      <SectionHero
        title="Measuring Search Quality"
        subtitle="If you can't measure it, you can't improve it."
      />

      <h4 className="text-sm font-semibold text-gray-200 mb-3">The Right Metrics</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="🎯" title="MRR — Primary">
          Average of 1/rank of first correct result. Target: <Stat value="0.7–0.8+" />.
        </Card>
        <Card icon="📊" title="NDCG@10 — Benchmark">
          Ranking quality with graded relevance. Standard for code search evaluation.
        </Card>
        <Card icon="🔭" title="Recall@100 — Ceiling">
          If relevant code isn't in top 100, no reranker can save it.
        </Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Building Eval Datasets</h4>
      <div className="space-y-2">
        {[
          ["Step 1: 100–200 manually curated pairs", "Cover common patterns: function lookup, conceptual, cross-file, error messages. Multiple languages. This gold set never gets automated away."],
          ["Step 2: 1,000+ synthetic queries via LLM", "Prompt LLM with code: \"What query would find this?\" Validate 20% manually. 93.9% accuracy at ~$0.00062/sample."],
          ["Step 3: Shadow indexing for A/B", "Production vs. candidate collection. Same queries, compare metrics. Swap alias to promote."],
        ].map(([title, desc]) => (
          <div key={title} className="bg-gray-900 border border-gray-800 rounded-lg p-3">
            <p className="text-xs font-medium text-gray-300">{title}</p>
            <p className="text-[11px] text-gray-500 mt-1">{desc}</p>
          </div>
        ))}
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Latency Targets</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="⚡" title="p50: 50–150ms">
          Instant. Embed ~30ms + search ~20ms + RRF ~5ms.
        </Card>
        <Card icon="⏱️" title="p95: 200–500ms">
          Acceptable. GitHub targets "well under 1s" at 200M+ repos.
        </Card>
        <Card icon="🚨" title="p99: 500ms–2s">
          Ceiling. Over 2s feels broken.
        </Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">The Two-Week MVP</h4>
      <CodeBlock>{`// Week 1–2: Prove the pipeline
repos  = pick(5–10 repos), branch = "main"
stack  = webhook → Service Bus → tree-sitter → AI Foundry → AI Search
measure(MRR, NDCG@10, cost)

// Week 3–4: Incremental updates
wire(webhooks via Event Grid)
verify(push_to_searchable < 30s)

// Week 5–6: Scale
expand(50–100 repos), add(dead-letter, hash-reuse)`}</CodeBlock>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Try It</h4>
      <p className="text-xs text-gray-400">
        Go to the <a href="/eval" className="text-indigo-400 hover:underline">Evaluation page</a> — open the Config panel,
        experiment with different retriever/ranker combinations, and compare metrics across runs. The trend charts
        show how each config change impacts MRR and NDCG.
      </p>
    </div>
  );
}

// ---------- AZURE ----------
function AzureSection() {
  return (
    <div className="space-y-6">
      <SectionHero
        title="Deploying on Azure"
        subtitle="A concrete mapping of every pipeline component to Azure services."
      />

      <h4 className="text-sm font-semibold text-gray-200 mb-3">The Azure-Native Pipeline</h4>
      <div className="flex flex-wrap items-center gap-2 py-3">
        {["🔔 Event Grid", "📨 Service Bus", "📦 Container Apps", "🧮 AI Foundry", "🔍 AI Search", "🌐 API (ACA)"].map((step, i, arr) => (
          <span key={step} className="flex items-center gap-2">
            <span className="bg-gray-900 border border-blue-500/30 rounded-lg px-3 py-2 text-xs font-medium text-blue-300">
              {step}
            </span>
            {i < arr.length - 1 && <span className="text-gray-600">→</span>}
          </span>
        ))}
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Vector Databases on Azure</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="🔍" title="Azure AI Search (Default)" accent="azure">
          Native BM25 + vector + semantic ranking + RRF in one service. Managed, scales to millions of vectors.
          Up to 1,000 indexes per service. Only Azure service with hybrid search + RRF out of the box.
        </Card>
        <Card icon="🌍" title="Cosmos DB for MongoDB (vCore)" accent="azure">
          DiskANN vector index. Good if already on Cosmos. Partition keys for tenancy.
          Hybrid search requires app-level BM25.
        </Card>
        <Card icon="🐘" title="PG Flexible + pgvector" accent="azure">
          pgvector is GA. Row-level security. 471 QPS at 99% recall on 50M vectors.
          Best for Postgres shops.
        </Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Queues & Eventing</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="📨" title="Service Bus (Primary)" accent="azure">
          Sessions, dead-letter, scheduled delivery, exactly-once. Priority queues: P1 user changes, P2 bulk indexing.
        </Card>
        <Card icon="⚡" title="Event Grid (Webhook relay)" accent="azure">
          Receives GitHub/GitLab/ADO webhooks. Built-in retry. Fan-out. Route to Service Bus.
        </Card>
        <Card icon="🌊" title="Event Hubs (High throughput)" accent="azure">
          Thousands of pushes/minute. Kafka-compatible. Overkill for most.
        </Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Compute</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="📦" title="Container Apps (Default)" accent="azure">
          Workers + API. Scale-to-zero. KEDA auto-scaling on queue depth. No K8s management.
        </Card>
        <Card icon="☸️" title="AKS" accent="azure">
          GPU node pools for self-hosted models. Qdrant/Weaviate/Zoekt containers. More ops, more control.
        </Card>
        <Card icon="⚙️" title="Functions" accent="azure">
          Lightweight webhook processing. Cold start concerns for hot paths. Good for glue logic.
        </Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Security & Identity</h4>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        <Card icon="🔐" title="Managed Identity" accent="azure">
          No keys in code. ACA, Functions, AKS authenticate to all Azure services via system-assigned identity.
        </Card>
        <Card icon="🔑" title="Key Vault" accent="azure">
          Third-party secrets (API keys, webhook secrets, PATs). Rotate without redeployment.
        </Card>
        <Card icon="🛡️" title="Private Endpoints + VNet" accent="azure">
          All services support private endpoints. Required for SOC 2 / enterprise.
        </Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Monthly Cost (1,000 repos)</h4>
      <div className="overflow-x-auto border border-gray-800 rounded-lg">
        <table className="w-full text-xs">
          <thead className="bg-gray-900">
            <tr className="border-b border-gray-800">
              <th className="text-left px-3 py-2 text-gray-400">Service</th>
              <th className="text-left px-3 py-2 text-gray-400">SKU</th>
              <th className="text-left px-3 py-2 text-gray-400">Est. Cost</th>
            </tr>
          </thead>
          <tbody>
            {[
              ["Azure AI Search", "Standard S1", "$250"],
              ["Embedding API", "Incremental", "$5–15"],
              ["Container Apps", "2 vCPU/4GB × 2–4", "$60–150"],
              ["Service Bus", "Standard", "$10–25"],
              ["Redis Cache", "Basic C1", "$40–80"],
              ["Blob Storage", "Hot + Cool", "$10–30"],
              ["App Insights", "Pay-per-use", "$10–30"],
              ["Total (API models)", "", "$385–560/mo"],
            ].map(([service, sku, cost], i) => (
              <tr key={service} className={`border-b border-gray-800/50 ${i === 7 ? "font-semibold" : ""}`}>
                <td className="px-3 py-2 text-gray-300">{service}</td>
                <td className="px-3 py-2 text-gray-400">{sku}</td>
                <td className="px-3 py-2 text-gray-400">{cost}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <Takeaway azure>
        <strong className="text-blue-400">Cost insight:</strong> At 60–100M queries/month, self-hosting Qdrant on D-series VMs
        becomes 50–75% cheaper than managed search. But start managed — optimize later.
      </Takeaway>
    </div>
  );
}

// ---------- OPERATIONS ----------
function OperationsSection() {
  return (
    <div className="space-y-6">
      <SectionHero
        title="Operations & Maintenance"
        subtitle="Monitoring, model upgrades, security, and cost optimization."
      />

      <h4 className="text-sm font-semibold text-gray-200 mb-3">What to Monitor</h4>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <Card icon="🕐" title="Index Freshness">Commit-to-indexed delta. Alert &gt;1hr. Critical &gt;4hr.</Card>
        <Card icon="📈" title="Query Latency">SLO: 99% under 500ms, 30-day rolling.</Card>
        <Card icon="💎" title="Cache Hit Rates">Target &gt;80% embedding cache.</Card>
        <Card icon="📐" title="Embedding Drift">Detect via MMD. Evidently AI, Azure ML monitoring.</Card>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Model Upgrades</h4>
      <p className="text-xs text-gray-400">
        Changing models requires <strong className="text-gray-200">full re-embedding</strong> — vectors are incompatible across models.
      </p>
      <div className="bg-gray-900 border border-gray-800 rounded-lg p-3 mt-2">
        <p className="text-xs font-medium text-gray-300">Blue-green deployment</p>
        <p className="text-[11px] text-gray-500 mt-1">
          Build v2 alongside v1. Dual-write new docs. Backfill in background. Canary traffic to v2.
          Compare MRR/NDCG. Switch alias. Keep v1 for rollback.
          <strong> Timeline:</strong> 10M chunks — API: 2–4hr. NC-series GPU: 3–6hr.
        </p>
      </div>

      <h4 className="text-sm font-semibold text-gray-200 mt-6 mb-3">Multi-Tenant Security</h4>
      <p className="text-xs text-gray-400">
        <strong className="text-gray-200">Pre-retrieval filtering</strong> — apply tenant_id and permission filters inside the query.
        The LLM never sees unauthorized results.
      </p>

      <Takeaway>
        <strong className="text-emerald-400">Embeddings can be reverse-engineered.</strong> Self-host on Azure GPU VMs for sensitive code.
        Encrypt at rest (SSE with CMK via Key Vault) and in transit (TLS 1.3). SOC 2 Type II is table stakes.
      </Takeaway>
    </div>
  );
}

// ---------- GLOSSARY ----------
function GlossarySection() {
  const groups = [
    {
      title: "Retrieval Methods",
      items: [
        ["BM25 / Trigram", "Keyword search. BM25 ranks by term frequency/rarity. Trigram indexes 3-char substrings. Fast, exact, great for identifiers."],
        ["Semantic Vector Search", "Converts code/queries to vectors; finds by geometric closeness. Understands meaning."],
        ["RRF (Reciprocal Rank Fusion)", "score = Σ 1/(60+rank). No tuning. Standard fusion method."],
        ["Two-Stage Retrieval", "Stage 1: top ~100 fast. Stage 2: cross-encoder rerank. +150ms, +5–15% NDCG."],
      ],
    },
    {
      title: "Ingestion & Indexing",
      items: [
        ["Event-driven Ingestion", "Push → webhook → queue → workers. Target: <30s push-to-searchable."],
        ["Tree-sitter", "Incremental parser, 100+ languages. Split at function/class boundaries."],
        ["AST-aware Chunking", "Split at syntax tree boundaries. +4.3 Recall@5 vs fixed-size."],
        ["Git SHA-1 Dedup", "Same content = same hash = skip embedding. Eliminates 60–80% redundant work."],
        ["NL Descriptions", "Embed LLM summaries of code. +12% similarity. Bridges vocabulary gap."],
      ],
    },
    {
      title: "Embedding Models",
      items: [
        ["Voyage Code 3", "Best for code. 92.3% NDCG@10. 32K context, Matryoshka. Direct API (not Foundry)."],
        ["Voyage 3.5 (Azure)", "Best general model on Foundry. Strong multilingual."],
        ["Jina Code 0.5B (Azure)", "Only code-specific model on Foundry. Self-hostable via TEI."],
        ["BGE-M3 (Azure)", "Dense + sparse + multi-vector. Can replace separate BM25 index."],
      ],
    },
    {
      title: "Metrics & Benchmarks",
      items: [
        ["MRR", "Mean Reciprocal Rank. Primary code search metric. SOTA: 0.7–0.8+."],
        ["NDCG@K", "Ranking quality with graded relevance. Standard benchmark metric."],
        ["Recall@K", "Fraction of relevant results in top K. @100 = retrieval ceiling."],
        ["CodeSearchNet", "2M pairs, 6 languages, 99 annotated queries. Foundational benchmark."],
        ["SWE-bench", "2,294 real issues + fixes. Realistic search proxy. 2,460 token queries."],
      ],
    },
    {
      title: "Azure Services",
      items: [
        ["Azure AI Search", "Managed hybrid search with native BM25 + vector + semantic ranking + RRF."],
        ["AI Foundry", "Azure's model catalog. Hosts OpenAI, Cohere, Voyage, Jina, open-source models."],
        ["Service Bus", "Enterprise message broker. Sessions, dead-letter, exactly-once."],
        ["Event Grid", "Webhook relay with retry and fan-out. Routes git pushes to Service Bus."],
        ["Container Apps", "Serverless containers. Scale-to-zero. KEDA auto-scaling on queue depth."],
        ["Managed Identity", "No API keys in code. Services authenticate via Azure AD system-assigned identity."],
      ],
    },
  ];

  return (
    <div className="space-y-6">
      <SectionHero
        title="Glossary"
        subtitle="Quick-reference definitions for every key term."
      />

      {groups.map((group) => (
        <div key={group.title}>
          <h4 className="text-[10px] font-mono font-medium text-gray-500 uppercase tracking-widest mb-2 pb-1 border-b border-gray-800">
            {group.title}
          </h4>
          <div className="space-y-1">
            {group.items.map(([term, def]) => (
              <div key={term} className="grid grid-cols-[180px_1fr] gap-3 py-2 border-b border-gray-800/50">
                <span className="text-xs font-mono font-medium text-blue-300">{term}</span>
                <span className="text-xs text-gray-400">{def}</span>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
