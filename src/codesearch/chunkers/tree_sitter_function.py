"""Tree-sitter function-level chunker — parse AST, one chunk per function.

Purpose:
    Recommended default chunker. Parses source files using tree-sitter AST
    grammars and emits one chunk per function/method definition. This aligns
    chunk boundaries with semantic units, so each chunk is a self-contained
    piece of logic — improving embedding quality and retrieval precision.

Hypothesis:
    Function-level chunks produce better retrieval quality than fixed-size
    because (a) each chunk has a coherent purpose the embedder can capture,
    (b) parent_scope metadata (class name) and imports help disambiguation,
    and (c) navigational queries ("find function X") match 1:1 with chunks.
    Expected: +5-15% MRR over fixed_size on the eval dataset.

Key behaviors:
    - Small sibling merging: functions under min_chunk_tokens are grouped
      with adjacent small siblings (within the same scope) to avoid
      low-quality tiny chunks.
    - Oversized node splitting: functions over max_chunk_tokens are split
      at logical boundaries (statements, blocks). Falls back to fixed-size
      splitting if no clean split is available.
    - Scope-aware merging: only merges functions that share the same
      parent_scope (class methods stay together, module functions stay
      together). Prevents cross-scope contamination.
    - Top-level code: code outside functions (module-level assignments,
      decorators, etc.) is grouped into separate chunks.

Tunable options:
    max_chunk_tokens (default 1000):
        Maximum tokens per chunk. Controls when oversized splitting kicks in.
    min_chunk_tokens (default 50):
        Minimum tokens before a function is considered "small" and merged
        with siblings. Lower = more fine-grained chunks.
    overlap_tokens (default 100):
        Used only for oversized fallback splitting.

Language support:
    Python, JavaScript, TypeScript, Java, Go, Rust, Ruby, C, C++, C#,
    PHP, Kotlin, Scala, Swift. Falls back to fixed_size for unsupported
    languages.

Open questions (see docs/plan/experiments.md):
    - EXP-001: How does nested function chunking behave? (closures, lambdas)
    - EXP-002: What % of functions exceed max_chunk_tokens in practice?
    - EXP-003: Does tree_sitter_class outperform this for OOP codebases?

Design doc: docs/plan/ingestion-pipeline.md § 3.5 (tree_sitter_function)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from codesearch.models import (
    Chunk,
    ChunkMetadata,
    compute_chunk_id,
    compute_content_hash,
)
from codesearch.tokenizers.base import TokenizerStrategy

log = logging.getLogger(__name__)

# Node types that represent "function-level" constructs per language.
FUNCTION_NODE_TYPES: dict[str, list[str]] = {
    "python": ["function_definition", "decorated_definition"],
    "javascript": ["function_declaration", "arrow_function", "method_definition"],
    "typescript": ["function_declaration", "arrow_function", "method_definition"],
    "tsx": ["function_declaration", "arrow_function", "method_definition"],
    "jsx": ["function_declaration", "arrow_function", "method_definition"],
    "java": ["method_declaration", "constructor_declaration"],
    "go": ["function_declaration", "method_declaration"],
    "rust": ["function_item", "impl_item"],
    "ruby": ["method", "singleton_method"],
    "c": ["function_definition"],
    "cpp": ["function_definition"],
    "c_sharp": ["method_declaration", "constructor_declaration"],
    "php": ["function_definition", "method_declaration"],
    "kotlin": ["function_declaration"],
    "scala": ["function_definition"],
    "swift": ["function_declaration"],
}

# Languages that have tree-sitter grammar support via tree-sitter-languages.
SUPPORTED_LANGUAGES = set(FUNCTION_NODE_TYPES.keys())


@dataclass
class _ASTNode:
    """Lightweight wrapper around a tree-sitter node for chunking."""

    text: str
    start_line: int  # 1-based
    end_line: int    # 1-based
    node_type: str
    parent_scope: str


class TreeSitterFunctionChunker:
    strategy_id = "tree_sitter_function"

    def __init__(self, config: dict | None = None, tokenizer: TokenizerStrategy | None = None):
        config = config or {}
        self.max_chunk_tokens: int = config.get("max_chunk_tokens", 1000)
        self.min_chunk_tokens: int = config.get("min_chunk_tokens", 50)
        self.overlap_tokens: int = config.get("overlap_tokens", 100)
        self.repo_id: str = config.get("repo_id", "")

        if tokenizer is None:
            from codesearch.tokenizers.character_estimate import CharacterEstimateTokenizer
            tokenizer = CharacterEstimateTokenizer()
        self.tokenizer = tokenizer

    def chunk(self, file_path: str, content: str, language: str) -> list[Chunk]:
        if not content.strip():
            return []

        if language not in SUPPORTED_LANGUAGES:
            # Fallback to fixed-size for unsupported languages
            from codesearch.chunkers.fixed_size import FixedSizeChunker
            fallback = FixedSizeChunker(
                config={
                    "max_chunk_tokens": self.max_chunk_tokens,
                    "overlap_tokens": self.overlap_tokens,
                    "repo_id": self.repo_id,
                },
                tokenizer=self.tokenizer,
            )
            return fallback.chunk(file_path, content, language)

        try:
            nodes = self._extract_function_nodes(content, language)
        except Exception as e:
            log.warning("tree-sitter parse failed for %s: %s — falling back to fixed_size", file_path, e)
            from codesearch.chunkers.fixed_size import FixedSizeChunker
            fallback = FixedSizeChunker(
                config={
                    "max_chunk_tokens": self.max_chunk_tokens,
                    "overlap_tokens": self.overlap_tokens,
                    "repo_id": self.repo_id,
                },
                tokenizer=self.tokenizer,
            )
            return fallback.chunk(file_path, content, language)

        if not nodes:
            # No functions found — treat entire file as one chunk (or split if too big)
            return self._make_chunks_from_text(file_path, content, language, "", "module")

        # Extract imports from the top of the file
        imports = self._extract_imports(content, language)

        # Merge small siblings, split oversized nodes
        groups = self._merge_small_nodes(nodes)
        chunks: list[Chunk] = []

        for group in groups:
            merged_text = "\n\n".join(n.text for n in group)
            token_count = self.tokenizer.count_tokens(merged_text)

            if token_count > self.max_chunk_tokens:
                # Split oversized
                sub_chunks = self._split_oversized(
                    merged_text, file_path, language,
                    group[0].parent_scope, group[0].node_type, imports,
                    start_line=group[0].start_line,
                )
                chunks.extend(sub_chunks)
            else:
                content_hash = compute_content_hash(merged_text)
                start_line = group[0].start_line
                end_line = group[-1].end_line
                chunk_id = compute_chunk_id(self.repo_id, file_path, content_hash, start_line)

                chunks.append(Chunk(
                    chunk_id=chunk_id,
                    repo_id=self.repo_id,
                    file_path=file_path,
                    language=language,
                    content=merged_text,
                    start_line=start_line,
                    end_line=end_line,
                    token_count=token_count,
                    content_hash=content_hash,
                    metadata=ChunkMetadata(
                        parent_scope=group[0].parent_scope,
                        node_type=group[0].node_type,
                        imports=imports,
                    ),
                ))

        return chunks

    # ------------------------------------------------------------------
    # tree-sitter AST extraction
    # ------------------------------------------------------------------

    def _extract_function_nodes(self, content: str, language: str) -> list[_ASTNode]:
        """Parse AST and extract function-level nodes."""
        import tree_sitter_languages

        parser = tree_sitter_languages.get_parser(language)
        tree = parser.parse(content.encode("utf-8"))

        target_types = set(FUNCTION_NODE_TYPES.get(language, []))
        nodes: list[_ASTNode] = []

        def _walk(node, parent_scope: str = ""):
            if node.type in target_types:
                text = content[node.start_byte:node.end_byte]
                nodes.append(_ASTNode(
                    text=text,
                    start_line=node.start_point[0] + 1,
                    end_line=node.end_point[0] + 1,
                    node_type=node.type,
                    parent_scope=parent_scope,
                ))
                return  # Don't recurse into function bodies

            # Track class scope
            scope = parent_scope
            if node.type in ("class_definition", "class_declaration", "class"):
                for child in node.children:
                    if child.type in ("identifier", "name"):
                        scope = f"class {content[child.start_byte:child.end_byte]}"
                        break

            for child in node.children:
                _walk(child, scope)

        _walk(tree.root_node)

        # Also capture top-level code that's not inside any function
        covered_ranges = set()
        for n in nodes:
            for line in range(n.start_line, n.end_line + 1):
                covered_ranges.add(line)

        lines = content.split("\n")
        top_level_lines: list[str] = []
        top_start: int | None = None

        for i, line in enumerate(lines, 1):
            if i not in covered_ranges and line.strip() and not self._is_import_line(line, language):
                if top_start is None:
                    top_start = i
                top_level_lines.append(line)
            else:
                if top_level_lines and top_start is not None:
                    text = "\n".join(top_level_lines)
                    if self.tokenizer.count_tokens(text) >= self.min_chunk_tokens // 2:
                        nodes.append(_ASTNode(
                            text=text,
                            start_line=top_start,
                            end_line=top_start + len(top_level_lines) - 1,
                            node_type="top_level",
                            parent_scope="",
                        ))
                    top_level_lines = []
                    top_start = None

        if top_level_lines and top_start is not None:
            text = "\n".join(top_level_lines)
            if self.tokenizer.count_tokens(text) >= self.min_chunk_tokens // 2:
                nodes.append(_ASTNode(
                    text=text,
                    start_line=top_start,
                    end_line=top_start + len(top_level_lines) - 1,
                    node_type="top_level",
                    parent_scope="",
                ))

        # Sort by start_line to maintain file order
        nodes.sort(key=lambda n: n.start_line)
        return nodes

    @staticmethod
    def _is_import_line(line: str, language: str) -> bool:
        stripped = line.strip()
        match language:
            case "python":
                return stripped.startswith("import ") or stripped.startswith("from ")
            case "javascript" | "typescript" | "tsx" | "jsx":
                return stripped.startswith("import ") or stripped.startswith("require(")
            case "go":
                return stripped.startswith("import ")
            case "java" | "kotlin" | "scala":
                return stripped.startswith("import ")
            case "rust":
                return stripped.startswith("use ")
            case "c" | "cpp":
                return stripped.startswith("#include ")
            case "c_sharp":
                return stripped.startswith("using ")
            case _:
                return False

    def _extract_imports(self, content: str, language: str) -> list[str]:
        imports: list[str] = []
        for line in content.split("\n"):
            if self._is_import_line(line, language):
                imports.append(line.strip())
            elif imports and line.strip() and not line.strip().startswith("#"):
                # Stop after the import block ends
                break
        return imports

    # ------------------------------------------------------------------
    # Small sibling merging
    # ------------------------------------------------------------------

    def _merge_small_nodes(self, nodes: list[_ASTNode]) -> list[list[_ASTNode]]:
        """Group small adjacent nodes into merged chunks.

        Only merges nodes that share the same parent_scope — class methods
        stay with their class, module-level functions stay together.
        """
        groups: list[list[_ASTNode]] = []
        current_group: list[_ASTNode] = []
        current_tokens = 0
        current_scope: str | None = None

        for node in nodes:
            node_tokens = self.tokenizer.count_tokens(node.text)

            # Break group on scope change (e.g., class → module)
            scope_changed = current_scope is not None and node.parent_scope != current_scope

            if scope_changed and current_group:
                groups.append(current_group)
                current_group = [node]
                current_tokens = node_tokens
                current_scope = node.parent_scope
            elif current_tokens + node_tokens > self.max_chunk_tokens and current_group:
                groups.append(current_group)
                current_group = [node]
                current_tokens = node_tokens
                current_scope = node.parent_scope
            elif node_tokens >= self.min_chunk_tokens and current_group:
                # This node is big enough on its own — flush the current group first
                groups.append(current_group)
                current_group = [node]
                current_tokens = node_tokens
                current_scope = node.parent_scope
            else:
                current_group.append(node)
                current_tokens += node_tokens
                current_scope = node.parent_scope

        if current_group:
            groups.append(current_group)

        return groups

    # ------------------------------------------------------------------
    # Oversized node splitting
    # ------------------------------------------------------------------

    def _split_oversized(
        self,
        text: str,
        file_path: str,
        language: str,
        parent_scope: str,
        node_type: str,
        imports: list[str],
        start_line: int,
    ) -> list[Chunk]:
        """Split a large text block into smaller chunks at line boundaries."""
        lines = text.split("\n")
        chunks: list[Chunk] = []
        current_lines: list[str] = []
        current_tokens = 0

        for i, line in enumerate(lines):
            line_tokens = self.tokenizer.count_tokens(line)
            if current_tokens + line_tokens > self.max_chunk_tokens and current_lines:
                chunk_text = "\n".join(current_lines)
                chunks.append(self._make_single_chunk(
                    file_path, chunk_text, language, parent_scope, node_type, imports,
                    start_line=start_line + (i - len(current_lines)),
                    end_line=start_line + i - 1,
                ))
                current_lines = [line]
                current_tokens = line_tokens
            else:
                current_lines.append(line)
                current_tokens += line_tokens

        if current_lines:
            chunk_text = "\n".join(current_lines)
            chunks.append(self._make_single_chunk(
                file_path, chunk_text, language, parent_scope, node_type, imports,
                start_line=start_line + (len(lines) - len(current_lines)),
                end_line=start_line + len(lines) - 1,
            ))

        return chunks

    def _make_single_chunk(
        self,
        file_path: str,
        text: str,
        language: str,
        parent_scope: str,
        node_type: str,
        imports: list[str],
        start_line: int,
        end_line: int,
    ) -> Chunk:
        content_hash = compute_content_hash(text)
        chunk_id = compute_chunk_id(self.repo_id, file_path, content_hash, start_line)
        return Chunk(
            chunk_id=chunk_id,
            repo_id=self.repo_id,
            file_path=file_path,
            language=language,
            content=text,
            start_line=start_line,
            end_line=end_line,
            token_count=self.tokenizer.count_tokens(text),
            content_hash=content_hash,
            metadata=ChunkMetadata(
                parent_scope=parent_scope,
                node_type=node_type,
                imports=imports,
            ),
        )

    def _make_chunks_from_text(
        self,
        file_path: str,
        text: str,
        language: str,
        parent_scope: str,
        node_type: str,
    ) -> list[Chunk]:
        """Create chunks from raw text, splitting if necessary."""
        token_count = self.tokenizer.count_tokens(text)
        if token_count <= self.max_chunk_tokens:
            content_hash = compute_content_hash(text)
            chunk_id = compute_chunk_id(self.repo_id, file_path, content_hash, 1)
            return [Chunk(
                chunk_id=chunk_id,
                repo_id=self.repo_id,
                file_path=file_path,
                language=language,
                content=text,
                start_line=1,
                end_line=text.count("\n") + 1,
                token_count=token_count,
                content_hash=content_hash,
                metadata=ChunkMetadata(parent_scope=parent_scope, node_type=node_type),
            )]

        return self._split_oversized(text, file_path, language, parent_scope, node_type, [], start_line=1)
