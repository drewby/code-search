# Ingestion Pipeline Design

**Author:** Parker (Data / ML Pipeline Engineer)
**Date:** 2026-05-12
**Status:** Draft — updated 2026-05-15 (multi-enrichment, configurable tokenizer)
**Last Updated:** 2026-05-15
**PRD Reference:** [docs/prd-code-search-mvp.md](../prd-code-search-mvp.md)
**Architecture Reference:** [docs/plan/architecture.md](architecture.md)
**Roadmap Reference:** [docs/plan/roadmap.md](roadmap.md)

---

## 1. Pipeline Overview

The ingestion pipeline takes public GitHub repos from source to searchable index through five sequential stages. For the MVP, this is a **synchronous, single-process** pipeline — no webhooks, no Service Bus, no background workers. The **same pipeline code** runs in two modes: CLI mode (`codesearch index`, prints progress to terminal) and UI mode (`POST /api/pipeline/run`, streams progress via WebSocket/SSE events). The pipeline orchestrator emits structured events throughout execution, consumed by either the CLI renderer or the web UI. *(Updated 2026-05-13)*

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  Repo Sync   │────▶│   Chunker    │────▶│  Enricher    │────▶│   Embedder   │────▶│ Index Writer  │
│              │     │              │     │              │     │              │     │              │
│ git clone/   │     │ tree-sitter  │     │ 1:N enrich-  │     │ batch embed  │     │ AI Search    │
│ git pull +   │     │ AST parse,   │     │ ments per    │     │ per enrich-  │     │ upsert,      │
│ diff detect  │     │ strategy     │     │ chunk, each  │     │ ment, w/     │     │ batch 1000,  │
│              │     │ pattern      │     │ independently│     │ content-hash │     │ delete stale │
│              │     │              │     │ embeddable   │     │ dedup        │     │              │
└──────────────┘     └──────────────┘     └──────────────┘     └──────────────┘     └──────────────┘
      │                     │                    │                    │                    │
      ▼                     ▼                    ▼                    ▼                    ▼
  Changeset            List[Chunk]       List[Enrichment]   Dict[field, Vector]    Index updated
  (per-file)          w/ content_hash     per chunk           (cached or new)
```

### Data contracts between stages

Each stage reads a well-defined input and writes a well-defined output. The pipeline orchestrator passes data in-memory between stages (no intermediate files for MVP).

| Stage | Input | Output | Cache check |
|-------|-------|--------|-------------|
| Repo Sync | Config (repo URLs) | `List[FileChange]` | `repos.last_indexed_sha` |
| Chunker | `FileChange` | `List[Chunk]` with `content_hash` | — |
| Enricher | `Chunk` | `List[Enrichment]` (1:N per chunk) | `enrichment_cache` by `(content_hash, enrichment_type, language)` |
| Embedder | `Enrichment.text` (per enrichment) | `Dict[field_name, Vector]` | `chunk_cache` by `(cache_key, model_id)` |
| Index Writer | `Chunk` + `List[Enrichment]` + `Dict[field, Vector]` | Upserted documents in AI Search | — |

### Pipeline orchestrator (Updated 2026-05-13)

The orchestrator is a straightforward function that emits structured events as it processes. The same function runs in CLI mode (events rendered to terminal) and UI mode (events streamed via WebSocket/SSE). No separate "local pipeline" vs "Azure pipeline" — just different `IndexWriter` implementations and different event consumers.

```python
def run_pipeline(
    config: PipelineConfig,
    incremental: bool = True,
    event_sink: EventSink | None = None,
) -> IndexingRun:
    sink = event_sink or NullEventSink()

    syncer = RepoSyncer(config.sync)
    tokenizer = TOKENIZER_REGISTRY[config.tokenizer.strategy](config.tokenizer)
    chunker = CHUNKER_REGISTRY[config.chunker.strategy](config.chunker, tokenizer)
    enricher = EnrichmentPipeline(config.enrichments)  # runs configured enrichment strategies
    embedder = EMBEDDER_REGISTRY[config.embedder.model_id](config.embedder)
    writer = INDEX_WRITER_REGISTRY[config.index.target](config.index)  # "azure_ai_search" or "sqlite"

    run = IndexingRun.start(config)

    for repo in config.repos:
        sink.emit(StageStarted(stage="repo_sync", repo_id=repo.repo_id))
        changeset = syncer.sync(repo, incremental=incremental)
        sink.emit(StageCompleted(stage="repo_sync", repo_id=repo.repo_id,
                                 detail={"files_changed": len(changeset.files)}))

        sink.emit(StageStarted(stage="chunking", repo_id=repo.repo_id))
        for i, file_change in enumerate(changeset.files):
            if file_change.change_type == "deleted":
                writer.delete_by_file(repo.repo_id, file_change.file_path)
                sink.emit(FileProcessed(repo_id=repo.repo_id, file_path=file_change.file_path,
                                        action="deleted"))
                continue

            chunks = chunker.chunk(
                file_change.file_path,
                file_change.content,
                file_change.language,
            )
            sink.emit(FileProcessed(repo_id=repo.repo_id, file_path=file_change.file_path,
                                    action="chunked", chunks_created=len(chunks)))

            for chunk in chunks:
                sink.emit(ChunkCreated(chunk_id=chunk.chunk_id, content_hash=chunk.content_hash))

                # 1:N enrichments per chunk (identity, summary, query predictions, etc.)
                enrichments = enricher.enrich(chunk)
                sink.emit(EnrichmentCompleted(chunk_id=chunk.chunk_id,
                                              enrichment_count=len(enrichments)))

                # Each enrichment gets its own embedding into a separate vector field
                vectors: dict[str, list[float]] = {}
                for enrichment in enrichments:
                    vector = embedder.embed_single(enrichment.text, enrichment.cache_key)
                    vectors[enrichment.field_name] = vector

                    if embedder.last_was_cached:
                        sink.emit(EmbeddingCached(chunk_id=chunk.chunk_id,
                                                  field_name=enrichment.field_name))
                    else:
                        sink.emit(EmbeddingComputed(chunk_id=chunk.chunk_id,
                                                    field_name=enrichment.field_name))

                writer.add(chunk, enrichments, vectors)

            sink.emit(StageProgress(stage="chunking", repo_id=repo.repo_id,
                                    files_done=i + 1, files_total=len(changeset.files)))

        sink.emit(StageCompleted(stage="chunking", repo_id=repo.repo_id))

        writer.flush()
        syncer.update_last_indexed_sha(repo, changeset.commit_sha)
        sink.emit(StageCompleted(stage="index_write", repo_id=repo.repo_id,
                                 detail={"docs_written": writer.metrics.docs_written}))

    run.complete()
    sink.emit(PipelineCompleted(run_id=run.run_id, summary=run.to_summary()))
    return run
```

This is intentionally simple. No parallelism, no async, no retry framework. If a run fails midway, re-run it — the content-hash caching means we don't re-pay for embeddings or summaries already computed. Idempotent upserts mean partial writes are safe.

---

## 2. Repo Sync Design

### 2.1 Purpose

Clone or update public GitHub repos on the local filesystem and detect which files changed since the last indexing run.

### 2.2 Clone/pull strategy

**First run (full sync):**
```bash
git clone --depth 1 --single-branch --branch <branch> <url> <local_path>
```
- Shallow clone to minimize disk and time. We only need the current tree, not full history.
- Store clones under a configurable `repos_dir` (default: `./data/repos/<repo_id>/`).

**Subsequent runs (incremental sync):**
```bash
cd <local_path>
git fetch origin <branch>
git diff --name-status <last_indexed_sha> origin/<branch> -- .
git checkout origin/<branch> -- .
```
- `git diff --name-status` gives us the changeset: `A` (added), `M` (modified), `D` (deleted), `R` (renamed).
- After capturing the diff, we update the working tree to the latest commit.

**Full re-index (`sync_mode: full`):**
- Delete the local clone directory and re-clone. Used when the index is corrupt, the repo was force-pushed, or we want a clean slate.

### 2.3 Changeset emission

```python
@dataclass
class FileChange:
    repo_id: str
    file_path: str          # relative to repo root
    language: str            # detected from extension
    content: str | None      # None for deletions
    change_type: str         # "added" | "modified" | "deleted" | "renamed"
    old_file_path: str | None  # populated for renames
    commit_sha: str

@dataclass
class Changeset:
    repo_id: str
    commit_sha: str          # the new HEAD after sync
    previous_sha: str | None # the SHA we last indexed
    files: list[FileChange]
    sync_mode: str           # "full" | "incremental"
```

For renames, we emit two records: a `deleted` for the old path and an `added` for the new path. This keeps the downstream pipeline simple — it never needs to understand renames as a concept. The old chunks get deleted from the index, the new chunks get inserted.

### 2.4 File filtering

Files are filtered **before** reading content, to avoid loading large binaries into memory:

| Filter | Method | Default |
|--------|--------|---------|
| Binary files | Extension blocklist (`.png`, `.jpg`, `.woff`, `.exe`, `.dll`, `.so`, `.zip`, etc.) | Enabled |
| Binary detection | `magic` bytes check (first 8KB for null bytes) | Enabled |
| Vendored/generated dirs | Glob patterns from config `exclude_patterns` | `node_modules/`, `vendor/`, `__pycache__/`, `dist/`, `.git/` |
| File size | `os.path.getsize()` before read | 1 MB default (`max_file_size_bytes`) |
| Minified files | Heuristic: average line length > 500 chars and > 5KB file size | Enabled |

The extension-to-language mapping uses a static lookup table covering common languages. Files with unknown extensions are skipped (or sent to the `fixed_size` fallback chunker if using the `hybrid` strategy).

```python
LANGUAGE_MAP = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".jsx": "jsx",
    ".java": "java",
    ".go": "go",
    ".rs": "rust",
    ".rb": "ruby",
    ".c": "c",
    ".cpp": "cpp",
    ".cs": "c_sharp",
    ".swift": "swift",
    ".kt": "kotlin",
    ".scala": "scala",
    ".php": "php",
    ".lua": "lua",
    ".sh": "bash",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".json": "json",
    ".md": "markdown",
    ".html": "html",
    ".css": "css",
    ".sql": "sql",
    ".toml": "toml",
    ".tf": "hcl",
}
```

### 2.5 Metadata tracking

After a successful sync, update the `repos` table in PostgreSQL:

```sql
UPDATE repos
SET last_indexed_sha = %(sha)s, last_indexed_at = now(), status = 'indexed'
WHERE repo_id = %(repo_id)s;
```

If the repo doesn't exist yet, insert it:

```sql
INSERT INTO repos (repo_id, url, branch, last_indexed_sha, last_indexed_at, status)
VALUES (%(repo_id)s, %(url)s, %(branch)s, %(sha)s, now(), 'indexed')
ON CONFLICT (repo_id) DO UPDATE
SET last_indexed_sha = %(sha)s, last_indexed_at = now(), status = 'indexed';
```

### 2.6 Edge cases

| Case | Handling |
|------|----------|
| Force push (history rewritten) | `git diff` may fail or produce unexpected results. Detect via `git merge-base` returning empty; fall back to full re-index. |
| Repo deleted or inaccessible | Log error, mark repo status as `error`, skip to next repo. Don't fail the entire run. |
| Empty repo | Skip — no files to index. |
| Submodules | Ignore. Don't recurse into `.gitmodules` paths. |
| Symlinks | Follow symlinks but skip if target is outside repo root (security). |
| Very large repos (>100K files) | Process changeset in streaming fashion, don't load full file list into memory at once. |

---

## 3. Chunking Strategy Design

### 3.1 Strategy pattern

Per Ripley's architecture, all chunkers implement the `ChunkerStrategy` protocol:

```python
class ChunkerStrategy(Protocol):
    strategy_id: str

    def chunk(
        self, file_path: str, content: str, language: str, config: dict
    ) -> list[Chunk]:
        ...
```

Strategies are registered in `CHUNKER_REGISTRY` by their `strategy_id` string. The pipeline config selects which one to use.

### 3.2 Chunk data model

Directly from PRD section 5.2:

```python
@dataclass
class Chunk:
    chunk_id: str         # SHA256(repo_id + file_path + content_hash + start_line)
                          # Stable across re-indexing: same content at same location = same ID.
                          # Unique per occurrence: identical code in two files gets two IDs
                          # (correct for search — we want separate results per file).
                          # content_hash-based embedding/summary caching handles dedup for API costs.
    repo_id: str
    file_path: str
    language: str
    content: str          # the chunk text
    start_line: int
    end_line: int
    token_count: int
    content_hash: str     # SHA256(content) — key for embedding/summary cache
    metadata: ChunkMetadata

@dataclass
class ChunkMetadata:
    parent_scope: str     # e.g. "class UserService"
    node_type: str        # e.g. "function_definition"
    imports: list[str]    # imports visible to this chunk
```

The `content_hash` is the critical field — it's the cache key for both the embedding and summary caches. Two chunks with identical text (across files, repos, or runs) share the same hash and avoid redundant API calls.

### 3.3 tree-sitter integration

**Grammar loading:**

We use `py-tree-sitter` (≥0.22) with the `tree-sitter-languages` package for pre-compiled grammars. This avoids compiling grammars from source during setup.

```python
import tree_sitter_languages

def get_parser(language: str) -> tree_sitter.Parser:
    """Get a tree-sitter parser for the given language."""
    parser = tree_sitter.Parser()
    ts_language = tree_sitter_languages.get_language(language)
    parser.set_language(ts_language)
    return parser
```

**AST parsing:**

```python
def parse_ast(content: str, language: str) -> tree_sitter.Tree:
    parser = get_parser(language)
    return parser.parse(content.encode("utf-8"))
```

**Node traversal for function-level chunking:**

Walk the AST looking for function/method/class nodes, depending on the strategy. The target node types vary by language:

```python
FUNCTION_NODE_TYPES = {
    "python": ["function_definition", "decorated_definition"],
    "javascript": ["function_declaration", "arrow_function", "method_definition"],
    "typescript": ["function_declaration", "arrow_function", "method_definition"],
    "java": ["method_declaration", "constructor_declaration"],
    "go": ["function_declaration", "method_declaration"],
    "rust": ["function_item", "impl_item"],
    "ruby": ["method", "singleton_method"],
    "c": ["function_definition"],
    "cpp": ["function_definition"],
    "c_sharp": ["method_declaration", "constructor_declaration"],
}
```

### 3.4 Tokenizer configuration (Updated 2026-05-15)

Different embedding models use different tokenizers. The tokenizer is used by the chunker for splitting decisions (`max_chunk_tokens`) and by the embedder for token counting. Rather than hardcoding `tiktoken` with `cl100k_base`, the tokenizer is configurable per pipeline run.

#### `TokenizerStrategy` protocol

```python
class TokenizerStrategy(Protocol):
    strategy_id: str

    def encode(self, text: str) -> list[int]:
        """Encode text to token IDs."""
        ...

    def decode(self, tokens: list[int]) -> str:
        """Decode token IDs back to text."""
        ...

    def count_tokens(self, text: str) -> int:
        """Count the number of tokens in the text."""
        ...
```

#### Strategy implementations

| Strategy ID | Backend | Use case |
|---|---|---|
| `tiktoken_cl100k` | `tiktoken` with `cl100k_base` | OpenAI `text-embedding-3-*`, `gpt-4o-mini` |
| `tiktoken_o200k` | `tiktoken` with `o200k_base` | Newer OpenAI models (GPT-4o, o-series) |
| `sentencepiece` | `sentencepiece` library | Voyage, Cohere, and other non-OpenAI models |
| `character_estimate` | `len(text) // 4` | Cheap fallback when exact counting isn't needed |

```python
TOKENIZER_REGISTRY: dict[str, type[TokenizerStrategy]] = {
    "tiktoken_cl100k": TiktokenCl100kTokenizer,
    "tiktoken_o200k": TiktokenO200kTokenizer,
    "sentencepiece": SentencePieceTokenizer,
    "character_estimate": CharacterEstimateTokenizer,
}

class TiktokenCl100kTokenizer:
    strategy_id = "tiktoken_cl100k"

    def __init__(self, config: dict):
        import tiktoken
        self.enc = tiktoken.get_encoding("cl100k_base")

    def encode(self, text: str) -> list[int]:
        return self.enc.encode(text)

    def decode(self, tokens: list[int]) -> str:
        return self.enc.decode(tokens)

    def count_tokens(self, text: str) -> int:
        return len(self.enc.encode(text))

class CharacterEstimateTokenizer:
    strategy_id = "character_estimate"

    def __init__(self, config: dict):
        self.chars_per_token = config.get("chars_per_token", 4)

    def encode(self, text: str) -> list[int]:
        raise NotImplementedError("character_estimate does not support encode/decode")

    def decode(self, tokens: list[int]) -> str:
        raise NotImplementedError("character_estimate does not support encode/decode")

    def count_tokens(self, text: str) -> int:
        return len(text) // self.chars_per_token
```

#### YAML config for tokenizer

```yaml
tokenizer:
  strategy: "tiktoken_cl100k"    # default, matches OpenAI embedding models

# For Voyage models:
tokenizer:
  strategy: "sentencepiece"
  model_path: "./data/tokenizers/voyage.model"  # local SPM model file

# Cheap fallback (no dependency install):
tokenizer:
  strategy: "character_estimate"
  chars_per_token: 4
```

The tokenizer is injected into the chunker at construction time. The chunker uses it for all token counting instead of directly importing `tiktoken`.

#### Configuration validation: tokenizer / embedding model pairing

The tokenizer is now configurable, but nothing prevents misconfiguration where the chunker's tokenizer diverges from the embedding model's native tokenizer. If they don't match, chunks sized to 1000 tiktoken tokens might be 1200 sentencepiece tokens, silently busting context windows or inflating costs. The `codesearch config validate` command should **warn** (not error) when the chunker tokenizer and embedder model use different token counting. It's a warning because there are valid reasons to mix — e.g., using a universal chunker across multiple embedding experiments — but the mismatch should be visible.

| Chunker tokenizer | Recommended embedding models | Notes |
|---|---|---|
| `tiktoken_cl100k` | `text-embedding-3-small`, `text-embedding-3-large` | OpenAI native tokenizer |
| `tiktoken_o200k` | GPT-4o-series, o-series | Newer OpenAI tokenizer |
| `sentencepiece` | `voyage-3.5`, `voyage-code-3`, Cohere models | Non-OpenAI models |
| `character_estimate` | Any (approximate) | Acceptable for prototyping; warn on production runs |

### 3.5 Strategy implementations

#### `fixed_size` — baseline

Split content every N tokens with M token overlap. Uses the configured tokenizer (default: `tiktoken_cl100k`) for token counting.

```python
class FixedSizeChunker:
    strategy_id = "fixed_size"

    def __init__(self, config: dict, tokenizer: TokenizerStrategy):
        self.tokenizer = tokenizer

    def chunk(self, file_path, content, language, config):
        tokens = self.tokenizer.encode(content)
        max_tokens = config.get("max_chunk_tokens", 1000)
        overlap = config.get("overlap_tokens", 100)
        chunks = []
        start = 0
        while start < len(tokens):
            end = min(start + max_tokens, len(tokens))
            chunk_text = self.tokenizer.decode(tokens[start:end])
            chunks.append(make_chunk(chunk_text, ...))
            start += max_tokens - overlap
        return chunks
```

No AST awareness. Every chunk is a token window. This is the baseline for comparing against tree-sitter strategies.

#### `tree_sitter_function` — recommended default

Parse the file with tree-sitter, walk the AST, emit one chunk per function/method definition. Handle two cases that break the simple one-function-one-chunk model:

**Small sibling merging:** If a function is under `min_chunk_tokens` (default 50), merge it with adjacent small siblings until the merged chunk exceeds `min_chunk_tokens` or hits `max_chunk_tokens`. This prevents tiny utility functions from becoming low-quality chunks.

```python
def merge_small_nodes(nodes: list[ASTNode], min_tokens: int, max_tokens: int) -> list[list[ASTNode]]:
    """Group small adjacent nodes into merged chunks."""
    groups = []
    current_group = []
    current_tokens = 0

    for node in nodes:
        node_tokens = count_tokens(node.text)
        if current_tokens + node_tokens > max_tokens and current_group:
            groups.append(current_group)
            current_group = [node]
            current_tokens = node_tokens
        else:
            current_group.append(node)
            current_tokens += node_tokens

    if current_group:
        groups.append(current_group)

    return groups
```

**Oversized node splitting:** If a function exceeds `max_chunk_tokens` (default 1000), split it using a **semantic-aware split**: try to break at logical boundaries within the function (blocks, loops, if-branches) using the AST subtree. If no clean split is available, fall back to fixed-size splitting of that single function's text.

```python
def split_oversized_node(node: ASTNode, max_tokens: int) -> list[str]:
    """Split a large AST node into smaller chunks at logical boundaries."""
    children = get_block_children(node)  # statements, declarations
    if len(children) > 1:
        # Try splitting at child boundaries
        return group_children_into_chunks(children, max_tokens)
    else:
        # Single massive block — fall back to fixed-size split
        return fixed_size_split(node.text, max_tokens, overlap=50)
```

**Top-level code:** Code that lives outside any function (module-level assignments, global statements, top-level expressions) is grouped into chunks using the small-sibling merging logic above.

**Context injection:** Each chunk gets `parent_scope` metadata by walking up the AST tree. If a function is inside a class, `parent_scope` = the class name. If it's a module-level function, `parent_scope` = the module/file path.

**Imports extraction:** The chunker extracts top-of-file imports and attaches them as `metadata.imports` to every chunk in that file. This helps retrieval match queries like "code that uses pandas" even when the chunk itself doesn't mention `import pandas`.

#### `tree_sitter_class` — class-level chunking

Same as `tree_sitter_function` but the primary split level is the class declaration. All methods within a class stay in one chunk. Useful for large OOP codebases where class cohesion matters more than individual method isolation.

Falls back to `tree_sitter_function` if a class exceeds `max_chunk_tokens`.

#### `file_level` — whole file

Entire file as one chunk, up to `max_chunk_tokens`. If the file exceeds the limit, fall back to `fixed_size`. Useful for small config files, shell scripts, and files without clear structural boundaries.

#### `hybrid` — production path

Uses tree-sitter for languages with grammar support. Falls back to `fixed_size` for unsupported languages.

```python
class HybridChunker:
    strategy_id = "hybrid"

    def chunk(self, file_path, content, language, config):
        if language in SUPPORTED_LANGUAGES:
            return TreeSitterFunctionChunker().chunk(file_path, content, language, config)
        else:
            return FixedSizeChunker().chunk(file_path, content, language, config)
```

### 3.6 Content hash computation

Every chunk gets a `content_hash` — SHA-256 of the raw chunk text. This is the cache key for embedding and summary reuse.

```python
import hashlib

def compute_content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()
```

The hash is computed on the **normalized** chunk text: trimmed trailing whitespace, normalized line endings to `\n`. This prevents whitespace-only changes from busting the cache.

### 3.7 Language support matrix

Languages with `tree-sitter-languages` grammar support (AST-aware chunking):

| Language | Grammar | Status | Notes |
|----------|---------|--------|-------|
| Python | `tree-sitter-python` | Ready | Primary test language |
| JavaScript | `tree-sitter-javascript` | Ready | Including JSX via separate grammar |
| TypeScript | `tree-sitter-typescript` | Ready | TSX included |
| Java | `tree-sitter-java` | Ready | |
| Go | `tree-sitter-go` | Ready | |
| Rust | `tree-sitter-rust` | Ready | |
| Ruby | `tree-sitter-ruby` | Ready | |
| C | `tree-sitter-c` | Ready | |
| C++ | `tree-sitter-cpp` | Ready | |
| C# | `tree-sitter-c-sharp` | Ready | |
| PHP | `tree-sitter-php` | Ready | |
| Swift | `tree-sitter-swift` | Available | Needs testing |
| Kotlin | `tree-sitter-kotlin` | Available | Needs testing |
| Scala | `tree-sitter-scala` | Available | Needs testing |

Languages without tree-sitter grammars fall back to `fixed_size` chunking when using the `hybrid` strategy. This includes most config/data formats (YAML, JSON, TOML, SQL) and markup (HTML, CSS, Markdown).

---

## 4. Enrichment Design (Updated 2026-05-15)

### 4.1 Purpose

Generate supplemental representations of each code chunk that improve search recall. The original design assumed 1 summary per chunk, but real-world search needs **1:N enrichments per chunk**. Each enrichment is independently embeddable into its own vector field, enabling multi-vector retrieval strategies.

Use cases for multiple enrichments:
- **Identity enrichment** — the raw code itself (always present)
- **English summary** — natural language description bridging query vocabulary to code syntax
- **Japanese summary** — same chunk described in Japanese for multilingual search
- **Query predictions (HyDE)** — LLM-generated hypothetical queries a user might type to find this chunk
- **Docstring extraction** — existing documentation pulled from the code

Each enrichment type produces text that gets embedded into a dedicated vector field in the index. Kane's retrieval pipeline can then run multi-vector RRF across any combination of these fields.

### 4.2 Enrichment data model

```python
@dataclass
class Enrichment:
    chunk_id: str
    enrichment_type: str     # "identity" | "summary" | "summary_ja" | "query_prediction" | "docstring"
    field_name: str          # vector field name in the index: "content_vector", "summary_vector", etc.
    text: str                # the enrichment text to embed
    language: str            # "en", "ja", "code", etc.
    model_id: str            # which LLM generated this (or "none" for identity/docstring)
    enrichment_version: str  # version string for cache invalidation
    cache_key: str           # derived: SHA256(content_hash + enrichment_type + language + enrichment_version)

@dataclass
class EnrichmentConfig:
    enrichment_type: str     # strategy ID
    field_name: str          # target vector field name
    language: str            # output language
    enabled: bool = True
    embedder: str | None = None  # optional: override pipeline-level embedder for this enrichment
    params: dict = field(default_factory=dict)  # strategy-specific params (model, prompt, etc.)
```

The `cache_key` is the critical change from the old design. Instead of caching by just `(content_hash, prompt_version)`, we cache by `(content_hash, enrichment_type, language, enrichment_version)`. This lets the same chunk have independently cached enrichments for different types and languages.

```python
def compute_enrichment_cache_key(content_hash: str, enrichment_type: str,
                                  language: str, version: str) -> str:
    raw = f"{content_hash}:{enrichment_type}:{language}:{version}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
```

### 4.3 EnrichmentStrategy protocol

```python
class EnrichmentStrategy(Protocol):
    strategy_id: str

    def enrich(self, chunk: Chunk, config: dict) -> Enrichment:
        """Produce a single enrichment for a chunk."""
        ...
```

### 4.4 Strategy implementations

#### `identity` — raw code (always present)

The chunk's own code text, treated as an enrichment. This is always included — it's the baseline that ensures code-to-code similarity search works.

```python
class IdentityEnrichment:
    strategy_id = "identity"

    def enrich(self, chunk: Chunk, config: dict) -> Enrichment:
        return Enrichment(
            chunk_id=chunk.chunk_id,
            enrichment_type="identity",
            field_name="content_vector",
            text=chunk.content,
            language="code",
            model_id="none",
            enrichment_version="v1",
            cache_key=compute_enrichment_cache_key(
                chunk.content_hash, "identity", "code", "v1"),
        )
```

#### `llm_summary` — natural language summary

The original summarizer, now one enrichment type among many. Sends chunk to an LLM for a 1–3 sentence functional description.

```python
class LlmSummaryEnrichment:
    strategy_id = "llm_summary"

    def enrich(self, chunk: Chunk, config: dict) -> Enrichment:
        language = config.get("language", "en")
        prompt_version = config.get("prompt_version", "v1")

        # Check enrichment cache
        cache_key = compute_enrichment_cache_key(
            chunk.content_hash, "llm_summary", language, prompt_version)
        cached = self.db.get_cached_enrichment(cache_key)
        if cached:
            self.metrics.enrichment_cache_hits += 1
            return cached

        summary_text = self._call_llm(chunk, language, config)
        enrichment = Enrichment(
            chunk_id=chunk.chunk_id,
            enrichment_type="llm_summary",
            field_name=config.get("field_name", f"summary_{language}_vector"),
            text=summary_text,
            language=language,
            model_id=config.get("model_id", "gpt-4o-mini"),
            enrichment_version=prompt_version,
            cache_key=cache_key,
        )
        self.db.cache_enrichment(cache_key, enrichment)
        self.metrics.enrichment_cache_misses += 1
        return enrichment
```

The `language` parameter controls the output language of the summary. English summary and Japanese summary are separate enrichments with separate cache keys:

```python
# Config example: two summaries for the same chunk
enrichments:
  - type: "llm_summary"
    field_name: "summary_vector"
    language: "en"
    params:
      model_id: "gpt-4o-mini"
      prompt_version: "v1"

  - type: "llm_summary"
    field_name: "summary_ja_vector"
    language: "ja"
    params:
      model_id: "gpt-4o-mini"
      prompt_version: "v1"
```

#### `query_prediction` — HyDE-style

LLM generates 3–5 hypothetical queries a user might type to find this chunk. Each query prediction set is concatenated and embedded as one vector. This is the HyDE (Hypothetical Document Embedding) technique — embed the query-space representation of the code.

```python
class QueryPredictionEnrichment:
    strategy_id = "query_prediction"

    PROMPT = """Given the following code chunk, generate 3-5 short search queries that a developer might type to find this code. Return one query per line.

Language: {language}
File: {file_path}

```{language}
{content}
```

Queries:"""

    def enrich(self, chunk: Chunk, config: dict) -> Enrichment:
        prompt_version = config.get("prompt_version", "v1")
        cache_key = compute_enrichment_cache_key(
            chunk.content_hash, "query_prediction", "en", prompt_version)

        cached = self.db.get_cached_enrichment(cache_key)
        if cached:
            return cached

        queries_text = self._call_llm(chunk, config)
        return Enrichment(
            chunk_id=chunk.chunk_id,
            enrichment_type="query_prediction",
            field_name="query_vector",
            text=queries_text,
            language="en",
            model_id=config.get("model_id", "gpt-4o-mini"),
            enrichment_version=prompt_version,
            cache_key=cache_key,
        )
```

#### `docstring_extract` — zero-cost

Extract existing docstrings or leading comments from the chunk. If none exist, returns an empty enrichment (skipped during embedding). Zero LLM calls for well-documented code.

#### `none` — skip enrichments entirely

Returns only the `identity` enrichment. The embedder embeds raw code only. This is the **cheap baseline** for pipeline testing — proves the pipeline end-to-end without LLM costs.

### 4.5 EnrichmentPipeline orchestrator

The `EnrichmentPipeline` runs all configured enrichment strategies for a single chunk and returns the combined list:

```python
class EnrichmentPipeline:
    def __init__(self, configs: list[EnrichmentConfig]):
        self.strategies: list[tuple[EnrichmentStrategy, dict]] = []
        for cfg in configs:
            strategy_cls = ENRICHMENT_REGISTRY[cfg.enrichment_type]
            self.strategies.append((strategy_cls(cfg.params), cfg.params))

    def enrich(self, chunk: Chunk) -> list[Enrichment]:
        enrichments = []
        for strategy, config in self.strategies:
            if config.get("enabled", True):
                enrichment = strategy.enrich(chunk, config)
                enrichments.append(enrichment)
        return enrichments

ENRICHMENT_REGISTRY: dict[str, type[EnrichmentStrategy]] = {
    "identity": IdentityEnrichment,
    "llm_summary": LlmSummaryEnrichment,
    "query_prediction": QueryPredictionEnrichment,
    "docstring_extract": DocstringExtractEnrichment,
    "none": NoneEnrichment,
}
```

### 4.6 Enrichment cache

Enrichments are cached in the `enrichment_cache` table (replaces the old `summary_cache`):

```
enrichment_cache
  cache_key          TEXT PRIMARY KEY     -- SHA256(content_hash + type + language + version)
  enrichment_type    TEXT NOT NULL
  language           TEXT NOT NULL
  text               TEXT NOT NULL
  model_id           TEXT NOT NULL
  enrichment_version TEXT NOT NULL
  created_at         TIMESTAMPTZ DEFAULT now()
```

The cache key includes the enrichment type and language, so changing from English-only to English+Japanese summaries only generates the new Japanese enrichments — the English ones are already cached.

### 4.7 Cost estimation

Using gpt-4o-mini as of mid-2026:
- Input: ~$0.15 per 1M tokens
- Output: ~$0.60 per 1M tokens

Per chunk per enrichment (average 500 input tokens, 150 output tokens):
- Cost per enrichment: ~$0.000165

For a medium codebase (~50K chunks) with 2 enrichments per chunk (summary_en + query_prediction):
- Full enrichment: ~$16.50
- Incremental run (5% changed): ~$0.83

The `identity` enrichment is free (no LLM call). The `docstring_extract` enrichment is free. Only LLM-based enrichments incur cost, and the cache ensures you never pay twice for the same enrichment.

### 4.8 YAML config for enrichments

```yaml
enrichments:
  # Always include identity (raw code) — this is the baseline
  - type: "identity"
    field_name: "content_vector"
    language: "code"
    # embedder: "voyage_code_3"  # optional: use a code-optimized model instead of pipeline default

  # English summary
  - type: "llm_summary"
    field_name: "summary_vector"
    language: "en"
    # embedder: "text-embedding-3-large"  # optional: NL-optimized model for summaries
    params:
      model_id: "gpt-4o-mini"
      prompt_version: "v1"

  # Japanese summary (optional)
  - type: "llm_summary"
    field_name: "summary_ja_vector"
    language: "ja"
    # embedder: "multilingual-e5-large"  # optional: multilingual model for non-English
    params:
      model_id: "gpt-4o-mini"
      prompt_version: "v1"

  # HyDE query predictions (optional)
  - type: "query_prediction"
    field_name: "query_vector"
    language: "en"
    params:
      model_id: "gpt-4o-mini"
      prompt_version: "v1"
      num_queries: 5
```

The field names in the enrichment config drive the vector fields in the index schema. Kane's retrieval pipeline can target any subset of these fields for multi-vector RRF.

**Per-enrichment embedder override (Updated 2026-05-15):** Each enrichment can optionally specify an `embedder` field to override the pipeline-level default embedder. If omitted, the pipeline default is used. This enables using code-optimized models (e.g., Voyage Code 3) for raw code embeddings and NL-optimized models (e.g., text-embedding-3-large) for summaries. The cache key already includes the enrichment type, so different embedders for the same content produce separate cache entries. Embedder instances are lazily created and shared across enrichments that reference the same model.

### 4.9 Vector field sizing

The enrichment model directly controls index storage. Each enabled enrichment adds a vector field per chunk, and vector fields dominate document size. Plan capacity based on your enrichment configuration.

| Configuration | Fields per chunk | Bytes per chunk | Max chunks (Basic 2GB) | Max chunks (Standard 25GB) |
|---|---|---|---|---|
| code_only (identity only) | 1 vector | ~6KB | ~330K | ~4.1M |
| code + en_summary | 2 vectors | ~12KB | ~165K | ~2M |
| code + en_summary + ja_summary | 3 vectors | ~18KB | ~110K | ~1.4M |
| code + en_summary + ja_summary + query_predictions | 4 vectors | ~24KB | ~83K | ~1M |
| all enrichments × 2 languages | 6+ vectors | ~36KB+ | ~55K | ~690K |

> **Note:** Vector sizes assume 1536-dimension float32 vectors (~6KB each). 3072-dimension vectors (e.g., `text-embedding-3-large` at full dimensions) double all sizes above.

Choose enrichments based on what you're measuring. Enable all for maximum retrieval quality experiments; enable fewer for cost/capacity optimization. Most experiments need only code + one summary language.

### 4.10 Batch optimization (future)

For the MVP, we call the LLM per-chunk per-enrichment (sequential). Batch optimization options for later:
- **Batch API:** gpt-4o-mini supports batch mode with 50% discount but 24-hour turnaround. Not suitable for interactive indexing.
- **Concurrent requests:** Use `asyncio.gather` with rate limiting to parallelize LLM calls. Post-MVP.

---

## 5. Embedder Design

### 5.1 Purpose

Convert chunk text (and/or summary text) into vector embeddings for similarity search.

### 5.2 API integration

The embedder supports multiple model backends via the strategy pattern:

| Strategy ID | API | SDK | Notes |
|---|---|---|---|
| `openai_v3_large` | Azure OpenAI | `openai` SDK | 3072 dimensions, 8K context |
| `openai_v3_small` | Azure OpenAI | `openai` SDK | 1536 dimensions, 8K context, cheapest baseline |
| `voyage_3_5` | Azure AI Foundry | `openai`-compatible | 1024 dimensions, 32K context |
| `voyage_code_3` | Voyage API | `voyageai` SDK | 1024 dimensions, 32K context, code-optimized |

All OpenAI-compatible APIs use the same client code path:

```python
from openai import AzureOpenAI

def embed_batch(texts: list[str], config: dict) -> list[list[float]]:
    client = AzureOpenAI(
        api_key=os.environ[config["api_key_env"]],
        azure_endpoint=config["api_endpoint"],
        api_version="2024-06-01",
    )
    response = client.embeddings.create(
        model=config["model_id"],
        input=texts,
    )
    return [item.embedding for item in response.data]
```

### 5.3 Batch processing and rate limiting

**Batch size:** Default 100 texts per API call. Azure OpenAI embedding API supports up to 2048 inputs per request, but smaller batches give better error isolation and progress tracking.

**Rate limiting:** Implemented as a simple token bucket with configurable RPM (requests per minute):

```python
import time

class RateLimiter:
    def __init__(self, rpm: int):
        self.interval = 60.0 / rpm
        self.last_request = 0.0

    def wait(self):
        elapsed = time.time() - self.last_request
        if elapsed < self.interval:
            time.sleep(self.interval - elapsed)
        self.last_request = time.time()
```

**Retry with exponential backoff:** On 429 (rate limit) or 5xx errors, retry up to `max_retries` (default 3) with exponential backoff: 1s, 2s, 4s.

### 5.4 Content-hash dedup

Before calling the embedding API, check the `chunk_cache` table:

```python
def embed_single(self, text: str, content_hash: str) -> list[float]:
    cached = self.db.get_cached_embedding(content_hash, self.model_id)
    if cached:
        self.metrics.embedding_cache_hits += 1
        return cached

    vector = self._call_api([text])[0]
    self.db.cache_embedding(content_hash, self.model_id, vector)
    self.metrics.embedding_cache_misses += 1
    return vector
```

For batch efficiency, we split the input into cached and uncached groups:

```python
def embed_batch_with_cache(self, items: list[tuple[str, str]]) -> list[list[float]]:
    """items: list of (text, content_hash) tuples."""
    results = [None] * len(items)
    uncached_indices = []
    uncached_texts = []

    # Check cache
    for i, (text, content_hash) in enumerate(items):
        cached = self.db.get_cached_embedding(content_hash, self.model_id)
        if cached:
            results[i] = cached
            self.metrics.embedding_cache_hits += 1
        else:
            uncached_indices.append(i)
            uncached_texts.append(text)

    # Embed uncached in batches
    for batch_start in range(0, len(uncached_texts), self.batch_size):
        batch = uncached_texts[batch_start : batch_start + self.batch_size]
        self.rate_limiter.wait()
        vectors = self._call_api(batch)

        for j, vector in enumerate(vectors):
            idx = uncached_indices[batch_start + j]
            results[idx] = vector
            content_hash = items[idx][1]
            self.db.cache_embedding(content_hash, self.model_id, vector)
            self.metrics.embedding_cache_misses += 1

    return results
```

### 5.5 Embed target modes (Updated 2026-05-15)

With the multi-enrichment model, the old `embed_target` config (`code_only`, `summary_only`, `both`) is replaced by the enrichment config itself. Each enrichment produces text that gets independently embedded. The embedder no longer decides *what* to embed — it just embeds whatever text the enrichment pipeline gives it.

The `embed_target` field is now deprecated in favor of the `enrichments` list in the pipeline config. For backward compatibility:

| Legacy `embed_target` | Equivalent enrichment config |
|---|---|
| `code_only` | `[{type: "identity", field_name: "content_vector"}]` |
| `summary_only` | `[{type: "llm_summary", field_name: "summary_vector"}]` |
| `both` | `[{type: "identity", field_name: "content_vector"}, {type: "llm_summary", field_name: "summary_vector"}]` |

The embedder's job simplifies to: given text and a cache key, return a vector.

```python
def embed_single(self, text: str, cache_key: str) -> list[float]:
    cached = self.db.get_cached_embedding(cache_key, self.model_id)
    if cached:
        self.metrics.embedding_cache_hits += 1
        self.last_was_cached = True
        return cached

    vector = self._call_api([text])[0]
    self.db.cache_embedding(cache_key, self.model_id, vector)
    self.metrics.embedding_cache_misses += 1
    self.last_was_cached = False
    return vector
```

Note the cache key is now the enrichment's `cache_key` (which includes enrichment type, language, and version) rather than the raw `content_hash`. This means embedding cache entries are scoped per enrichment — changing your summary prompt only re-embeds summaries, not code vectors.

### 5.6 Embedding cache table

```
chunk_cache
  content_hash       TEXT NOT NULL
  embedding_model    TEXT NOT NULL
  embedding_vector   BYTEA               -- serialized float array (not pgvector for MVP)
  created_at         TIMESTAMPTZ DEFAULT now()
  PRIMARY KEY (content_hash, embedding_model)
```

**Why BYTEA instead of pgvector's VECTOR type:** We're not running vector similarity queries against the cache. It's a pure key-value lookup by `(content_hash, model_id)`. BYTEA avoids the pgvector extension dependency for the metadata database. The actual vector search happens in Azure AI Search.

Serialization: `struct.pack` for float arrays, or `numpy.ndarray.tobytes()`.

### 5.7 Matryoshka dimension reduction

Some models (OpenAI v3 series) support Matryoshka embeddings — embed at full dimensions, then truncate and re-normalize for smaller storage:

```python
def reduce_dimensions(vector: list[float], target_dims: int) -> list[float]:
    truncated = vector[:target_dims]
    norm = sum(x * x for x in truncated) ** 0.5
    return [x / norm for x in truncated]
```

This is configured via the `dimensions` field in the embedder config. If `dimensions` < the model's native output, we truncate and normalize.

---

## 6. Index Writer Design

### 6.1 Purpose

Write chunks, metadata, summaries, and embeddings into Azure AI Search as searchable documents.

### 6.2 Azure AI Search SDK integration

```python
from azure.search.documents import SearchClient
from azure.core.credentials import AzureKeyCredential

class IndexWriter:
    def __init__(self, config: dict):
        self.client = SearchClient(
            endpoint=f"https://{config['search_service']}.search.windows.net",
            index_name=config["index_name"],
            credential=AzureKeyCredential(os.environ[config["api_key_env"]]),
        )
        self.batch = []
        self.batch_size = 1000  # Azure AI Search max per request
        self.metrics = IndexWriterMetrics()
```

### 6.3 Upsert strategy

All writes use `merge_or_upload` — this is an idempotent upsert:
- If a document with the same `id` (chunk_id) exists, merge the fields.
- If it doesn't exist, create it.

```python
def add(self, chunk: Chunk, enrichments: list[Enrichment],
        vectors: dict[str, list[float]]):
    doc = {
        "id": chunk.chunk_id,
        "repo_id": chunk.repo_id,
        "file_path": chunk.file_path,
        "language": chunk.language,
        "content": chunk.content,
        "start_line": chunk.start_line,
        "end_line": chunk.end_line,
        "token_count": chunk.token_count,
        "parent_scope": chunk.metadata.parent_scope,
        "node_type": chunk.metadata.node_type,
        "imports": chunk.metadata.imports,
        "content_hash": chunk.content_hash,
        "commit_sha": chunk.commit_sha,
        "embedding_model": self.model_id,
        "indexed_at": datetime.utcnow().isoformat(),
    }

    # Store enrichment texts as document fields (for display / BM25)
    for enrichment in enrichments:
        if enrichment.enrichment_type == "llm_summary":
            # Use language-specific field: "summary", "summary_ja", etc.
            field_key = "summary" if enrichment.language == "en" else f"summary_{enrichment.language}"
            doc[field_key] = enrichment.text
        elif enrichment.enrichment_type == "query_prediction":
            doc["query_predictions"] = enrichment.text

    # Store vectors in their enrichment-driven field names
    for field_name, vector in vectors.items():
        doc[field_name] = vector

    self.batch.append(doc)

    if len(self.batch) >= self.batch_size:
        self.flush()
```

### 6.4 Batch upload

Azure AI Search supports up to 1000 documents per batch. We accumulate documents and flush when the batch is full or at the end of a repo.

```python
def flush(self):
    if not self.batch:
        return
    try:
        result = self.client.merge_or_upload_documents(self.batch)
        succeeded = sum(1 for r in result if r.succeeded)
        failed = sum(1 for r in result if not r.succeeded)
        self.metrics.docs_written += succeeded
        self.metrics.docs_failed += failed
        if failed > 0:
            for r in result:
                if not r.succeeded:
                    log.error(f"Index write failed: {r.key} — {r.error_message}")
    finally:
        self.batch = []
```

### 6.5 Delete handling

When a file is deleted or modified, we need to remove its old chunks from the index. Two scenarios:

**File deleted:** Remove all chunks for that file:

```python
def delete_by_file(self, repo_id: str, file_path: str):
    # Search for all chunks matching this file
    results = self.client.search(
        search_text="*",
        filter=f"repo_id eq '{repo_id}' and file_path eq '{file_path}'",
        select=["id"],
    )
    ids_to_delete = [doc["id"] for doc in results]
    if ids_to_delete:
        self.client.delete_documents([{"id": id} for id in ids_to_delete])
        self.metrics.docs_deleted += len(ids_to_delete)
```

**File modified:** Delete old chunks, then insert new ones. The pipeline orchestrator handles this: the `Changeset` emits `modified` files, the orchestrator deletes old chunks by file, then re-chunks and writes new ones.

### 6.6 Index schema

Per PRD section 5.5 and Ripley's architecture doc section 3.5. The schema is created by Brett's infrastructure or by a CLI command (`codesearch index create`). The Index Writer assumes the schema already exists.

Key fields for the ingestion pipeline to populate:

| Field | Type | Source |
|-------|------|--------|
| `id` | String (key) | `chunk.chunk_id` |
| `repo_id` | String | `chunk.repo_id` |
| `file_path` | String | `chunk.file_path` |
| `language` | String | `chunk.language` |
| `content` | String | `chunk.content` |
| `summary` | String | Enrichment text (type=`llm_summary`, lang=`en`) |
| `summary_ja` | String | Enrichment text (type=`llm_summary`, lang=`ja`) — optional |
| `query_predictions` | String | Enrichment text (type=`query_prediction`) — optional |
| `start_line` | Int32 | `chunk.start_line` |
| `end_line` | Int32 | `chunk.end_line` |
| `token_count` | Int32 | `chunk.token_count` |
| `parent_scope` | String | `chunk.metadata.parent_scope` |
| `node_type` | String | `chunk.metadata.node_type` |
| `imports` | Collection(String) | `chunk.metadata.imports` |
| `content_hash` | String | `chunk.content_hash` |
| `commit_sha` | String | `changeset.commit_sha` |
| `embedding_model` | String | `config.embedder.model_id` |
| `content_vector` | Collection(Single) | Embedder output for identity enrichment |
| `summary_vector` | Collection(Single) | Embedder output for summary enrichment (nullable) |
| `summary_ja_vector` | Collection(Single) | Embedder output for Japanese summary (nullable) |
| `query_vector` | Collection(Single) | Embedder output for query predictions (nullable) |
| `indexed_at` | DateTimeOffset | Current time at write |

Vector field names are driven by the enrichment config's `field_name`, not hardcoded. The fields above are the expected defaults. If a new enrichment type is added (e.g., `summary_ko_vector` for Korean), it gets a new vector field — no code changes needed in the writer, only a schema update in the index.

---

## 7. Incremental Indexing

This is the core engineering challenge. The goal: after the initial full index, subsequent runs should only process what changed, reusing cached embeddings and summaries for unchanged code. A no-op run (no code changes) should cost zero API calls.

### 7.1 Flow

```
1. git fetch + git diff --name-status (last_indexed_sha → HEAD)
     ↓
2. Filter changeset: skip binaries, vendored, oversized
     ↓
3. For each changed file:
   a. deleted   → delete all chunks for that file from the index
   b. added     → chunk → summarize → embed → write
   c. modified  → delete old chunks → re-chunk → compare content_hashes:
                   - unchanged hash → reuse cached embedding + summary
                   - changed hash   → summarize → embed → write
   d. renamed   → delete old path → add new path (same as delete + add)
     ↓
4. Update repos.last_indexed_sha
```

### 7.2 Chunk-hash comparison for modified files

When a file is modified, the new chunks may partially overlap with the old chunks. The content hash determines what to reuse:

```python
def process_modified_file(file_change: FileChange, chunker, enricher, embedder, writer):
    # Delete old chunks from the index
    writer.delete_by_file(file_change.repo_id, file_change.file_path)

    # Create new chunks
    new_chunks = chunker.chunk(file_change.file_path, file_change.content, file_change.language)

    for chunk in new_chunks:
        # Enricher checks enrichment_cache per enrichment type — cache hit if text unchanged
        enrichments = enricher.enrich(chunk)

        # Embedder checks chunk_cache per enrichment cache_key — cache hit if text unchanged
        vectors = {
            e.field_name: embedder.embed_single(e.text, e.cache_key)
            for e in enrichments
        }

        writer.add(chunk, enrichments, vectors)
```

The key insight: even though we delete all old chunks from the index for a modified file (because chunk boundaries may shift), we **don't lose** the embeddings or summaries. Those are cached by `content_hash` in PostgreSQL. If the same text appears in the re-chunked output, the cache handles it.

### 7.3 Idempotent upserts

All index writes use `merge_or_upload`. Running the same indexing operation twice produces the same result. This means:
- Interrupted runs can be safely re-run.
- No need for transaction management or rollback logic.
- The `chunk_id` (`SHA256(repo_id + file_path + content_hash + start_line)`) is deterministic and **stable across re-indexing**. Adding a function above a chunk doesn't change the chunk's ID as long as its content and start line remain the same. This stability matters because eval judgments are keyed by `chunk_id` — an unstable ID orphans previously graded results. If a function moves to a different line, it gets a new ID, but the embedding cache (keyed by `content_hash`) still avoids re-embedding.

### 7.4 Edge case handling

| Scenario | Detection | Handling |
|----------|-----------|----------|
| **Force push** | `git merge-base <old_sha> <new_sha>` returns no common ancestor | Fall back to full re-index for that repo |
| **Rename** | `git diff --name-status` reports `R` status | Emit as delete(old_path) + add(new_path). Content-hash cache still applies if content didn't change. |
| **Deleted file** | `git diff --name-status` reports `D` status | Delete all chunks from index by `(repo_id, file_path)` |
| **Binary file appears** | File filter catches it during changeset processing | Skip — no chunks emitted |
| **File grows beyond size limit** | `os.path.getsize()` check | Skip — log a warning |
| **Concurrent runs** | Not supported for MVP | Document as a known limitation. Single-process only. |
| **Repo history diverged** | Git fetch fails or returns unexpected state | Mark repo as `error`, skip, continue with other repos |

### 7.5 Commit SHA tracking

The `last_indexed_sha` in the `repos` table is updated only after all chunks for that repo are successfully written to the index. If the run fails partway through, the SHA isn't updated, and the next run will re-process from the old SHA (safe due to idempotent upserts).

---

## 8. Cost Optimization

### 8.1 Embedding cache hit rate

The primary cost lever. Track and log:

```python
@dataclass
class EmbeddingMetrics:
    cache_hits: int = 0
    cache_misses: int = 0
    api_calls: int = 0
    tokens_consumed: int = 0

    @property
    def cache_hit_rate(self) -> float:
        total = self.cache_hits + self.cache_misses
        return self.cache_hits / total if total > 0 else 0.0
```

**Target:** >90% cache hit rate on incremental runs. On a full re-index of an unchanged repo, 100% cache hits (everything already cached from the first run).

### 8.2 Enrichment cache hit rate

Same tracking as embeddings:

```python
@dataclass
class EnrichmentMetrics:
    cache_hits: int = 0
    cache_misses: int = 0
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def cache_hit_rate(self) -> float:
        total = self.cache_hits + self.cache_misses
        return self.cache_hits / total if total > 0 else 0.0
```

### 8.3 Batch API call optimization

- **Embedding:** Batch uncached chunks into groups of `batch_size` (default 100) per API call. One API call for 100 embeddings is cheaper and faster than 100 individual calls.
- **Summarization:** Per-chunk for MVP (sequential). Batch optimization is post-MVP.

### 8.4 Cost per run logging

Each `IndexingRun` logs:

| Metric | Source |
|--------|--------|
| `embedding_api_calls` | Embedder metrics |
| `embedding_tokens_consumed` | Sum of token counts for uncached embeddings |
| `embedding_cost_estimate` | `tokens * price_per_token` for the configured model |
| `enrichment_llm_calls` | Enrichment metrics |
| `enrichment_input_tokens` | Sum of input token counts |
| `enrichment_output_tokens` | Sum of output token counts |
| `enrichment_cost_estimate` | `(input_tokens * input_price + output_tokens * output_price)` |
| `total_cost_estimate` | `embedding_cost + enrichment_cost` |
| `embedding_cache_hit_rate` | Embedder metrics |
| `enrichment_cache_hit_rate` | Enrichment metrics |

These metrics are written to the `indexing_runs` table and to structured JSON log output for every run.

### 8.5 Cost estimation by model

| Model | Price per 1M tokens | Est. cost per 50K chunks (full run) |
|-------|---------------------|-------------------------------------|
| `text-embedding-3-small` | $0.02 | $0.50 |
| `text-embedding-3-large` | $0.13 | $3.25 |
| `voyage-3.5` | $0.06 | $1.50 |
| `voyage-code-3` | $0.06 | $1.50 |

Embedding costs are small compared to summarization. The cache makes incremental costs negligible.

---

## 9. Dependencies

### 9.1 From Brett (Infra / Platform)

| Dependency | Needed by | Notes |
|------------|-----------|-------|
| Azure AI Search (Free/Basic) | Week 2 | Index Writer needs an endpoint and admin key |
| Azure PostgreSQL Flexible Server | Week 2 | Metadata DB, embedding cache, summary cache |
| Azure OpenAI (gpt-4o-mini) | Week 2 | Embedder baseline + summarizer |
| Azure AI Foundry (Voyage 3.5) | Week 3 | Second embedding model for comparison |
| PostgreSQL schema migrations | Week 2 | Lambert owns schema; Brett provisions the server |
| Blob Storage | Week 1 (optional) | For repo clones; local filesystem works for MVP |

### 9.2 From Kane (Search / Retrieval)

| Dependency | Needed by | Notes |
|------------|-----------|-------|
| Index schema finalized | Week 2 | I populate it, Kane defines what retrieval needs |
| `embed_target` guidance | Week 3 | Kane's eval results determine whether to embed code, summary, or both |
| Vector field configuration | Week 2 | HNSW params (`m`, `efConstruction`, `metric`), dimensions |

### 9.3 From Ripley (Architect)

| Dependency | Needed by | Notes |
|------------|-----------|-------|
| Data model / interface review | Week 1 | Confirm `Chunk`, `Summary`, `FileChange` contracts |
| Strategy registry pattern | Week 1 | Already in architecture.md — confirmed |

### 9.4 From Lambert (Backend)

| Dependency | Needed by | Notes |
|------------|-----------|-------|
| PostgreSQL schema migrations | Week 2 | Tables: `repos`, `chunk_cache`, `summary_cache`, `indexing_runs` |
| CLI scaffolding (`codesearch sync`, `codesearch index`) | Week 3 | Lambert builds CLI, I provide the callable functions |

---

## 10. Implementation Timeline

Aligned with the roadmap:

| Week | Deliverable | Priority |
|------|-------------|----------|
| Week 1 | `fixed_size` chunker, repo sync (clone + filter), language detection | P0 |
| Week 1 | This design doc, embedding model research | P0 |
| Week 2 | `tree_sitter_function` chunker, OpenAI embedder, Index Writer | P0 |
| Week 2 | End-to-end: one repo → chunks → embeddings → AI Search | P0 |
| Week 3 | `none` + `llm_summary` summarizers, embedding cache, Voyage 3.5 | P0 |
| Week 3 | `summary_vector` path, summary cache | P1 |
| Week 4 | `tree_sitter_class` + `hybrid` chunkers, model comparison support | P1 |
| Week 5 | Incremental indexing (`--incremental`), summary cache, cost tracking | P0 |
| Week 6 | Scale to 3–5 repos, performance profiling | P1 |

### MVP scope guard

Things I am **not** building for the MVP:
- Webhook-based ingestion
- Azure Service Bus / message queues
- Async/parallel processing
- Worker pools or distributed processing
- Real-time push-to-searchable latency
- Branch-aware indexing (main branch only)
- Self-hosted embedding models
- GPU infrastructure

---

## 11. Interactive Pipeline Mode (Updated 2026-05-13)

### 11.1 Overview

The pipeline must support an interactive/visual mode where the web UI shows each pipeline stage visually, users pick different strategy options per stage through the UI, and the pipeline reports progress in real-time. The **same pipeline code** runs in both CLI and UI modes — the only difference is the `EventSink` implementation and the `IndexWriter` target.

```
┌────────────────────────────────────────────────────────────────────────┐
│  Web UI                                                                │
│                                                                        │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────┐│
│  │ Repo Sync│──▶│ Chunker  │──▶│Summarizer│──▶│ Embedder │──▶│Writer││
│  │ ██████░░ │   │ ████░░░░ │   │ ░░░░░░░░ │   │ ░░░░░░░░ │   │░░░░░││
│  │ 3/5 repos│   │120 chunks│   │  pending │   │  pending │   │pend. ││
│  └──────────┘   └──────────┘   └──────────┘   └──────────┘   └──────┘│
│                                                                        │
│  Strategy selectors:                                                   │
│  Chunker: [tree_sitter_function ▼]  Enrichments: [identity + llm_summary ▼]│
│  Embedder: [voyage_3_5 ▼]          Index Target: [sqlite ▼]          │
│                                                                        │
│  Live stats: 42 files | 1,230 chunks | 980 embeddings (82% cached)   │
└────────────────────────────────────────────────────────────────────────┘
```

### 11.2 Shared pipeline execution model

| Mode | Entry point | EventSink | IndexWriter | Metadata store |
|------|-------------|-----------|-------------|----------------|
| CLI | `codesearch index` | `CliEventSink` (prints progress bars/tables to terminal) | Per config: `AzureSearchIndexWriter` or `SQLiteIndexWriter` | Per config: PostgreSQL or SQLite |
| UI | `POST /api/pipeline/run` | `WebSocketEventSink` (streams JSON events to connected clients) | Per config: `AzureSearchIndexWriter` or `SQLiteIndexWriter` | Per config: PostgreSQL or SQLite |

Both modes call the **same `run_pipeline()` function** (section 1). The pipeline orchestrator has no knowledge of CLI vs UI — it just emits events to whatever `EventSink` it was given.

### 11.3 UI-driven pipeline configuration

The pipeline configuration (currently YAML-only) must also be constructable through the web UI:

1. User selects strategies per stage from dropdowns (populated from `CHUNKER_REGISTRY`, `SUMMARIZER_REGISTRY`, etc.)
2. User fills in stage-specific config (max tokens, batch size, model, etc.) via form fields
3. UI generates the equivalent `PipelineConfig` object and passes it to `run_pipeline()`
4. The UI can also export the config as YAML for reproducibility / CLI reuse

```python
# API endpoint for UI-driven pipeline runs
@router.post("/api/pipeline/run")
async def run_pipeline_from_ui(config: PipelineConfigRequest) -> StreamingResponse:
    pipeline_config = config.to_pipeline_config()  # same PipelineConfig as YAML produces

    async def event_stream():
        sink = AsyncEventSink()
        # Run pipeline in background thread, stream events via SSE
        task = asyncio.create_task(
            asyncio.to_thread(run_pipeline, pipeline_config, event_sink=sink)
        )
        async for event in sink:
            yield f"data: {event.to_json()}\n\n"
        await task

    return StreamingResponse(event_stream(), media_type="text/event-stream")
```

**Config interchangeability:** YAML config and UI config produce the same `PipelineConfig` dataclass. A user can:
- Start in the UI, tweak settings, export to YAML → run via CLI with that YAML
- Start with a YAML file, load it into the UI → adjust and re-run interactively

```python
# UI config request mirrors the YAML structure exactly
@dataclass
class PipelineConfigRequest:
    repos: list[RepoConfig]
    sync: SyncConfig
    tokenizer: TokenizerConfig     # tokenizer strategy + params
    chunker: ChunkerConfig         # strategy + params
    enrichments: list[EnrichmentConfig]  # 1:N enrichment strategies
    embedder: EmbedderConfig       # model_id + params
    index: IndexConfig             # target ("azure_ai_search" | "sqlite") + params

    def to_pipeline_config(self) -> PipelineConfig:
        """Convert UI request to the same PipelineConfig that YAML loading produces."""
        return PipelineConfig(**asdict(self))

    def to_yaml(self) -> str:
        """Export to YAML for CLI reuse."""
        return yaml.dump(asdict(self), default_flow_style=False)
```

### 11.4 Strategy enumeration endpoint

The UI needs to know which strategies are available and what config fields each requires:

```python
@router.get("/api/pipeline/strategies")
def list_strategies() -> dict:
    return {
        "chunker": [
            {"strategy_id": sid, "config_schema": get_config_schema(cls)}
            for sid, cls in CHUNKER_REGISTRY.items()
        ],
        "enrichment": [
            {"strategy_id": sid, "config_schema": get_config_schema(cls)}
            for sid, cls in ENRICHMENT_REGISTRY.items()
        ],
        "tokenizer": [
            {"strategy_id": sid, "config_schema": get_config_schema(cls)}
            for sid, cls in TOKENIZER_REGISTRY.items()
        ],
        "embedder": [
            {"strategy_id": sid, "config_schema": get_config_schema(cls)}
            for sid, cls in EMBEDDER_REGISTRY.items()
        ],
        "index_target": [
            {"target_id": "azure_ai_search", "config_schema": AzureSearchConfig.schema()},
            {"target_id": "sqlite", "config_schema": SQLiteConfig.schema()},
        ],
    }
```

---

## 12. Pipeline Progress & Event System (Updated 2026-05-13)

### 12.1 Event types

The pipeline orchestrator emits structured events as it processes. These events feed the UI's pipeline visualization and the CLI's progress output.

```python
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

@dataclass
class PipelineEvent:
    event_type: str
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())

@dataclass
class StageStarted(PipelineEvent):
    event_type: str = "stage_started"
    stage: str = ""             # "repo_sync" | "chunking" | "enriching" | "embedding" | "index_write"
    repo_id: str = ""

@dataclass
class StageProgress(PipelineEvent):
    event_type: str = "stage_progress"
    stage: str = ""
    repo_id: str = ""
    files_done: int = 0
    files_total: int = 0

@dataclass
class StageCompleted(PipelineEvent):
    event_type: str = "stage_completed"
    stage: str = ""
    repo_id: str = ""
    detail: dict[str, Any] = field(default_factory=dict)

@dataclass
class FileProcessed(PipelineEvent):
    event_type: str = "file_processed"
    repo_id: str = ""
    file_path: str = ""
    action: str = ""            # "chunked" | "deleted" | "skipped"
    chunks_created: int = 0

@dataclass
class ChunkCreated(PipelineEvent):
    event_type: str = "chunk_created"
    chunk_id: str = ""
    content_hash: str = ""

@dataclass
class EmbeddingComputed(PipelineEvent):
    event_type: str = "embedding_computed"
    chunk_id: str = ""
    field_name: str = ""        # which vector field was computed

@dataclass
class EmbeddingCached(PipelineEvent):
    event_type: str = "embedding_cached"
    chunk_id: str = ""
    field_name: str = ""        # which vector field was cached

@dataclass
class EnrichmentCompleted(PipelineEvent):
    event_type: str = "enrichment_completed"
    chunk_id: str = ""
    enrichment_count: int = 0   # number of enrichments produced for this chunk

@dataclass
class ErrorEvent(PipelineEvent):
    event_type: str = "error"
    stage: str = ""
    message: str = ""
    detail: dict[str, Any] = field(default_factory=dict)

@dataclass
class PipelineCompleted(PipelineEvent):
    event_type: str = "pipeline_completed"
    run_id: str = ""
    summary: dict[str, Any] = field(default_factory=dict)
```

### 12.2 EventSink protocol

```python
class EventSink(Protocol):
    def emit(self, event: PipelineEvent) -> None: ...

class NullEventSink:
    """No-op sink for headless / testing runs."""
    def emit(self, event: PipelineEvent) -> None:
        pass

class CliEventSink:
    """Renders events as terminal progress bars and log lines."""
    def emit(self, event: PipelineEvent) -> None:
        match event.event_type:
            case "stage_started":
                print(f"▶ {event.stage} started ({event.repo_id})")
            case "stage_progress":
                pct = (event.files_done / event.files_total * 100) if event.files_total else 0
                print(f"  [{event.files_done}/{event.files_total}] {pct:.0f}%", end="\r")
            case "stage_completed":
                print(f"✓ {event.stage} completed ({event.repo_id})")
            case "file_processed":
                print(f"  {event.action}: {event.file_path} ({event.chunks_created} chunks)")
            case "embedding_cached":
                pass  # suppress per-chunk noise in CLI; summary shown at end
            case "error":
                print(f"✗ Error in {event.stage}: {event.message}", file=sys.stderr)
            case "pipeline_completed":
                self._print_summary(event.summary)

class WebSocketEventSink:
    """Streams events as JSON to connected WebSocket clients."""
    def __init__(self, connections: list[WebSocket]):
        self.connections = connections

    def emit(self, event: PipelineEvent) -> None:
        data = json.dumps(asdict(event))
        for ws in self.connections:
            asyncio.run_coroutine_threadsafe(ws.send_text(data), self.loop)

class AsyncEventSink:
    """Async queue-based sink for SSE streaming from FastAPI."""
    def __init__(self):
        self._queue: asyncio.Queue[PipelineEvent | None] = asyncio.Queue()

    def emit(self, event: PipelineEvent) -> None:
        self._queue.put_nowait(event)

    async def __aiter__(self):
        while True:
            event = await self._queue.get()
            if event is None:
                break
            yield event

    def close(self):
        self._queue.put_nowait(None)
```

### 12.3 Event flow diagram

```
run_pipeline(config, event_sink=sink)
  │
  ├── emit(StageStarted("repo_sync", repo))
  │     └── CLI: "▶ repo_sync started"  /  UI: stage box turns yellow
  ├── syncer.sync()
  ├── emit(StageCompleted("repo_sync", repo, {files_changed: 42}))
  │     └── CLI: "✓ repo_sync completed" /  UI: stage box turns green, shows "42 files"
  │
  ├── emit(StageStarted("chunking", repo))
  │     └── UI: chunking stage box turns yellow
  │
  ├── for each file:
  │     ├── chunker.chunk() → chunks
  │     ├── emit(FileProcessed(file, "chunked", len(chunks)))
  │     │     └── UI: file counter increments, chunk counter increments
  │     │
  │     ├── for each chunk:
  │     │     ├── emit(ChunkCreated(chunk_id))
  │     │     ├── enricher.enrich() → enrichments
  │     │     ├── emit(EnrichmentCompleted(chunk_id, len(enrichments)))
  │     │     │     └── UI: enrichment counter increments
  │     │     ├── for each enrichment:
  │     │     │     ├── embedder.embed()
  │     │     │     ├── emit(EmbeddingComputed(chunk_id, field_name))
  │     │     │     │   OR  emit(EmbeddingCached(chunk_id, field_name))
  │     │     │     │     └── UI: embedding counter increments, cache hit counter increments
  │     │     └── writer.add()
  │     │
  │     └── emit(StageProgress("chunking", files_done, files_total))
  │           └── CLI: progress bar updates  /  UI: progress bar fills
  │
  ├── emit(StageCompleted("chunking", repo))
  ├── writer.flush()
  ├── emit(StageCompleted("index_write", repo))
  │
  └── emit(PipelineCompleted(run_id, summary))
        └── CLI: prints summary table  /  UI: shows completion card with stats
```

---

## 13. Dual Index Writer (Updated 2026-05-13)

### 13.1 IndexWriter protocol

The `IndexWriter` is now a protocol with two implementations. The user selects the target through the UI config or YAML config.

```python
class IndexWriterStrategy(Protocol):
    """Base protocol for all index writer implementations."""
    target_id: str

    def add(self, chunk: Chunk, enrichments: list[Enrichment],
            vectors: dict[str, list[float]]) -> None: ...

    def delete_by_file(self, repo_id: str, file_path: str) -> None: ...

    def flush(self) -> None: ...

    @property
    def metrics(self) -> IndexWriterMetrics: ...


INDEX_WRITER_REGISTRY: dict[str, type[IndexWriterStrategy]] = {
    "azure_ai_search": AzureSearchIndexWriter,   # existing IndexWriter
    "sqlite": SQLiteIndexWriter,                  # new local writer
}
```

### 13.2 AzureSearchIndexWriter

The existing `IndexWriter` (section 6), renamed for clarity. Uses `azure-search-documents` SDK. Requires Azure AI Search service endpoint and admin key. No code changes — just implements the `IndexWriterStrategy` protocol.

### 13.3 SQLiteIndexWriter

Writes chunks, metadata, summaries, and embeddings into a local SQLite database. Used for local-only mode (no Azure dependency). The SQLite index supports basic text search via FTS5 and exact-match vector lookup (not HNSW similarity — for local experimentation, we do brute-force cosine similarity over the stored vectors).

```python
class SQLiteIndexWriter:
    target_id = "sqlite"

    def __init__(self, config: dict):
        self.db_path = config.get("db_path", "./data/codesearch.db")
        self.conn = sqlite3.connect(self.db_path)
        self._ensure_schema()
        self.batch = []
        self.batch_size = config.get("batch_size", 500)
        self._metrics = IndexWriterMetrics()

    def add(self, chunk, enrichments, vectors):
        doc = {
            "id": chunk.chunk_id,
            "repo_id": chunk.repo_id,
            "file_path": chunk.file_path,
            "language": chunk.language,
            "content": chunk.content,
            "summary": next((e.text for e in enrichments
                             if e.enrichment_type == "llm_summary" and e.language == "en"), ""),
            "start_line": chunk.start_line,
            "end_line": chunk.end_line,
            "token_count": chunk.token_count,
            "parent_scope": chunk.metadata.parent_scope,
            "node_type": chunk.metadata.node_type,
            "imports": json.dumps(chunk.metadata.imports),
            "content_hash": chunk.content_hash,
            "commit_sha": chunk.commit_sha,
            "content_vector": self._serialize_vector(vectors.get("content_vector")),
            "summary_vector": self._serialize_vector(vectors.get("summary_vector")),
            "indexed_at": datetime.utcnow().isoformat(),
        }
        self.batch.append(doc)
        if len(self.batch) >= self.batch_size:
            self.flush()

    def delete_by_file(self, repo_id, file_path):
        self.conn.execute(
            "DELETE FROM chunks WHERE repo_id = ? AND file_path = ?",
            (repo_id, file_path),
        )
        self.conn.commit()

    def flush(self):
        if not self.batch:
            return
        self.conn.executemany(
            """INSERT OR REPLACE INTO chunks
            (id, repo_id, file_path, language, content, summary, start_line, end_line,
             token_count, parent_scope, node_type, imports, content_hash, commit_sha,
             content_vector, summary_vector, indexed_at)
            VALUES (:id, :repo_id, :file_path, :language, :content, :summary, :start_line,
                    :end_line, :token_count, :parent_scope, :node_type, :imports,
                    :content_hash, :commit_sha, :content_vector, :summary_vector, :indexed_at)""",
            self.batch,
        )
        self.conn.commit()
        self._metrics.docs_written += len(self.batch)
        self.batch = []

    @staticmethod
    def _serialize_vector(vec: list[float]) -> bytes:
        import struct
        return struct.pack(f"{len(vec)}f", *vec)
```

### 13.4 YAML config for index target

```yaml
# Azure AI Search target (default)
index:
  target: "azure_ai_search"
  search_service: "${AZURE_SEARCH_SERVICE}"
  index_name: "code-search-experiment-01"
  api_key_env: "AZURE_SEARCH_ADMIN_KEY"
  vector_config:
    algorithm: "hnsw"
    m: 4
    ef_construction: 400
    ef_search: 500
    metric: "cosine"

# SQLite target (local-only mode)
index:
  target: "sqlite"
  db_path: "./data/codesearch.db"
```

---

## 14. Local-Only Mode (Updated 2026-05-13)

### 14.1 Overview

When running locally without Azure, all persistence uses SQLite instead of PostgreSQL and Azure AI Search. Everything lives in a single SQLite database file (or a few files). This removes all cloud dependencies for local experimentation.

| Component | Azure Mode | Local-Only Mode |
|-----------|------------|-----------------|
| Repo metadata (`repos` table) | PostgreSQL | SQLite |
| Embedding cache (`chunk_cache`) | PostgreSQL | SQLite |
| Summary cache (`summary_cache`) | PostgreSQL | SQLite |
| Indexing runs (`indexing_runs`) | PostgreSQL | SQLite |
| Search index | Azure AI Search | SQLite (FTS5 + brute-force vector) |
| Eval results | PostgreSQL | SQLite |

### 14.2 Metadata store abstraction

The metadata store (`db.py`) gets a protocol with two implementations:

```python
class MetadataStore(Protocol):
    """Abstraction over PostgreSQL / SQLite for pipeline metadata."""

    def get_repo(self, repo_id: str) -> RepoRecord | None: ...
    def upsert_repo(self, repo: RepoRecord) -> None: ...

    def get_cached_embedding(self, cache_key: str, model_id: str) -> list[float] | None: ...
    def cache_embedding(self, cache_key: str, model_id: str, vector: list[float]) -> None: ...

    def get_cached_enrichment(self, cache_key: str) -> Enrichment | None: ...
    def cache_enrichment(self, cache_key: str, enrichment: Enrichment) -> None: ...

    def start_indexing_run(self, config: PipelineConfig) -> IndexingRun: ...
    def complete_indexing_run(self, run: IndexingRun) -> None: ...


METADATA_STORE_REGISTRY: dict[str, type[MetadataStore]] = {
    "postgresql": PostgresMetadataStore,   # existing implementation
    "sqlite": SQLiteMetadataStore,         # new local implementation
}
```

### 14.3 SQLite database schema

All local-mode data lives in a single file (default: `./data/codesearch.db`).

```sql
-- Repo tracking
CREATE TABLE IF NOT EXISTS repos (
    repo_id        TEXT PRIMARY KEY,
    url            TEXT NOT NULL,
    branch         TEXT NOT NULL,
    last_indexed_sha TEXT,
    last_indexed_at  TEXT,   -- ISO 8601
    status         TEXT DEFAULT 'new'
);

-- Embedding cache (same semantics as PostgreSQL chunk_cache)
CREATE TABLE IF NOT EXISTS chunk_cache (
    content_hash    TEXT NOT NULL,
    embedding_model TEXT NOT NULL,
    embedding_vector BLOB NOT NULL,   -- struct-packed float array
    created_at      TEXT DEFAULT (datetime('now')),
    PRIMARY KEY (content_hash, embedding_model)
);

-- Enrichment cache (replaces old summary_cache — supports 1:N enrichments per chunk)
CREATE TABLE IF NOT EXISTS enrichment_cache (
    cache_key        TEXT PRIMARY KEY,   -- SHA256(content_hash + type + language + version)
    enrichment_type  TEXT NOT NULL,
    language         TEXT NOT NULL,
    text             TEXT NOT NULL,
    model_id         TEXT NOT NULL,
    enrichment_version TEXT NOT NULL,
    created_at       TEXT DEFAULT (datetime('now'))
);

-- Indexing run history
CREATE TABLE IF NOT EXISTS indexing_runs (
    run_id          TEXT PRIMARY KEY,
    repo_id         TEXT,
    started_at      TEXT NOT NULL,
    completed_at    TEXT,
    files_processed INTEGER,
    chunks_created  INTEGER,
    embeddings_computed INTEGER,
    embeddings_cached   INTEGER,
    cost_estimate   REAL,
    config_snapshot TEXT NOT NULL   -- JSON
);

-- Search index (replaces Azure AI Search for local mode)
CREATE TABLE IF NOT EXISTS chunks (
    id              TEXT PRIMARY KEY,
    repo_id         TEXT NOT NULL,
    file_path       TEXT NOT NULL,
    language        TEXT NOT NULL,
    content         TEXT NOT NULL,
    summary         TEXT,
    start_line      INTEGER,
    end_line        INTEGER,
    token_count     INTEGER,
    parent_scope    TEXT,
    node_type       TEXT,
    imports         TEXT,           -- JSON array
    content_hash    TEXT NOT NULL,
    commit_sha      TEXT,
    content_vector  BLOB,           -- struct-packed float array
    summary_vector  BLOB,
    indexed_at      TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_chunks_repo_file ON chunks(repo_id, file_path);
CREATE INDEX IF NOT EXISTS idx_chunks_language ON chunks(language);
CREATE INDEX IF NOT EXISTS idx_chunks_content_hash ON chunks(content_hash);

-- FTS5 virtual table for BM25 text search (local equivalent of Azure AI Search BM25)
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    content,
    summary,
    content='chunks',
    content_rowid='rowid'
);

-- Triggers to keep FTS index in sync with chunks table
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, content, summary)
    VALUES (new.rowid, new.content, new.summary);
END;

CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, content, summary)
    VALUES ('delete', old.rowid, old.content, old.summary);
END;

CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, content, summary)
    VALUES ('delete', old.rowid, old.content, old.summary);
    INSERT INTO chunks_fts(rowid, content, summary)
    VALUES (new.rowid, new.content, new.summary);
END;

-- Eval tables (same structure as PostgreSQL)
CREATE TABLE IF NOT EXISTS eval_runs (
    run_id          TEXT PRIMARY KEY,
    config_snapshot TEXT NOT NULL,   -- JSON
    dataset_version TEXT NOT NULL,
    metrics_json    TEXT NOT NULL,   -- JSON
    created_at      TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS eval_judgments (
    judgment_id     TEXT PRIMARY KEY,
    query_text      TEXT NOT NULL,
    chunk_id        TEXT NOT NULL,
    relevance_score INTEGER NOT NULL CHECK (relevance_score BETWEEN 0 AND 3),
    judged_by       TEXT NOT NULL,
    created_at      TEXT DEFAULT (datetime('now'))
);
```

### 14.4 Vector search in SQLite (local mode)

For local experimentation, vector search is brute-force cosine similarity over the stored vectors. This is acceptable for small-to-medium datasets (up to ~100K chunks). Not suitable for production — that's what Azure AI Search is for.

```python
import struct
import math

class SQLiteVectorSearch:
    """Brute-force cosine similarity search over SQLite-stored vectors."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def search(self, query_vector: list[float], top_k: int = 100,
               repo_id: str | None = None) -> list[tuple[str, float]]:
        where = "WHERE content_vector IS NOT NULL"
        params = []
        if repo_id:
            where += " AND repo_id = ?"
            params.append(repo_id)

        rows = self.conn.execute(
            f"SELECT id, content_vector FROM chunks {where}", params
        ).fetchall()

        scored = []
        for chunk_id, vec_blob in rows:
            stored_vec = self._deserialize_vector(vec_blob)
            score = self._cosine_similarity(query_vector, stored_vec)
            scored.append((chunk_id, score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]

    @staticmethod
    def _deserialize_vector(blob: bytes) -> list[float]:
        n = len(blob) // 4  # 4 bytes per float32
        return list(struct.unpack(f"{n}f", blob))

    @staticmethod
    def _cosine_similarity(a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(x * x for x in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)
```

### 14.5 YAML config for local-only mode

```yaml
pipeline:
  name: "local-experiment"
  version: "1.0"
  storage_mode: "sqlite"            # "postgresql" (default) or "sqlite"

database:
  backend: "sqlite"
  db_path: "./data/codesearch.db"   # single file for everything

index:
  target: "sqlite"
  db_path: "./data/codesearch.db"   # same file (or separate if preferred)

tokenizer:
  strategy: "tiktoken_cl100k"       # matches OpenAI embedding models

# Embedding still needs an API key (OpenAI, Voyage, etc.)
# but no Azure Search, no PostgreSQL
embedder:
  model_id: "openai_v3_small"
  api_endpoint: "https://api.openai.com/v1"
  api_key_env: "OPENAI_API_KEY"
  dimensions: 1536
  batch_size: 100

# Enrichments — identity only for fully free local mode
enrichments:
  - type: "identity"
    field_name: "content_vector"
    language: "code"
```

### 14.6 Local vs Azure feature comparison

| Feature | Local (SQLite) | Azure (PostgreSQL + AI Search) |
|---------|---------------|-------------------------------|
| Text search (BM25) | FTS5 — good quality, same BM25 algorithm | Azure AI Search — production-grade |
| Vector search | Brute-force cosine — O(n), fine for <100K chunks | HNSW — O(log n), scales to millions |
| Hybrid search (RRF) | Manual RRF over FTS5 + brute-force | Native RRF in Azure AI Search |
| Multi-vector fields | Supported (separate columns) | Supported (separate vector fields) |
| Semantic ranker | Not available | Azure AI Search built-in option |
| Setup complexity | `pip install` and go | Azure subscription + Bicep deploy |
| Cost | Free (except embedding API calls) | ~$75/mo Azure AI Search + PostgreSQL |
| Data durability | Local file | Managed cloud services |
| Concurrent access | SQLite WAL mode (limited) | Full MVCC |

---

## 15. Pipeline Configuration via UI (Updated 2026-05-13)

### 15.1 Config construction flow

```
┌──────────────────────────┐
│  Web UI Config Builder   │
│                          │
│  1. Select strategies    │◄── GET /api/pipeline/strategies
│  2. Fill config fields   │    (returns available strategies + config schemas)
│  3. Preview YAML         │
│  4. Run pipeline         │──► POST /api/pipeline/run  (with PipelineConfig JSON)
│  5. Export YAML           │──► downloadable .yaml file
└──────────────────────────┘

┌──────────────────────────┐
│  CLI Config Flow         │
│                          │
│  1. Edit YAML file       │
│  2. codesearch index     │──► loads YAML → PipelineConfig → run_pipeline()
│     --config my.yaml     │
└──────────────────────────┘
```

Both paths produce the same `PipelineConfig` dataclass. The UI just provides a visual way to construct it.

### 15.2 Config schema for UI rendering

Each strategy class exposes a `config_schema()` classmethod that returns JSON Schema describing its configurable fields. The UI renders form fields from this schema.

```python
class TreeSitterFunctionChunker:
    strategy_id = "tree_sitter_function"

    @classmethod
    def config_schema(cls) -> dict:
        return {
            "type": "object",
            "properties": {
                "min_chunk_tokens": {
                    "type": "integer", "default": 50,
                    "description": "Minimum token count before merging small siblings",
                },
                "max_chunk_tokens": {
                    "type": "integer", "default": 1000,
                    "description": "Maximum token count per chunk",
                },
                "overlap_tokens": {
                    "type": "integer", "default": 0,
                    "description": "Token overlap between chunks (only for fallback splitting)",
                },
            },
        }
```

The `GET /api/pipeline/strategies` endpoint (section 11.4) returns all strategies with their schemas. The UI dynamically renders the right form fields when the user selects a strategy from the dropdown.

---

## 16. Updated Dependencies (Updated 2026-05-13)

### 16.1 From Ash (Frontend)

| Dependency | Needed by | Notes |
|------------|-----------|-------|
| Pipeline visualization component | Week 3 | Renders the five-stage pipeline with progress bars and stats from WebSocket/SSE events |
| Strategy selector dropdowns | Week 3 | Populated from `GET /api/pipeline/strategies`, renders config forms from JSON Schema |
| YAML export/import | Week 4 | Export current UI config as YAML file; import YAML to populate UI forms |
| WebSocket/SSE event consumer | Week 3 | Connects to `POST /api/pipeline/run` SSE stream, dispatches events to UI components |

### 16.2 From Lambert (Backend)

| Dependency | Needed by | Notes |
|------------|-----------|-------|
| `POST /api/pipeline/run` endpoint | Week 3 | Accepts PipelineConfig JSON, runs pipeline in background, streams SSE events |
| `GET /api/pipeline/strategies` endpoint | Week 3 | Returns available strategies with config schemas |
| `MetadataStore` protocol implementation | Week 3 | PostgreSQL implementation of the new `MetadataStore` protocol |
| SQLite metadata store | Week 3 | SQLite implementation of `MetadataStore` for local-only mode |
