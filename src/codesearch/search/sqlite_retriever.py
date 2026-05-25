"""SQLite-backed retriever: FTS5 (BM25) + brute-force cosine + manual RRF.

Purpose:
    Local-only retrieval backend. Implements BM25 text search (via FTS5),
    vector similarity search (brute-force cosine over stored BLOBs), and
    hybrid search (BM25 + vector fused via Reciprocal Rank Fusion).
    No Azure dependency — everything runs against the local SQLite index.

Retrieval strategies:
    bm25_only:     FTS5 full-text search on content + summary fields.
    vector_only:   Brute-force cosine similarity on content_vector.
    hybrid_rrf:    BM25 + vector fused via RRF (k=60).
    hybrid_rrf_summary:  BM25 + content_vector + summary_vector RRF.

Hypothesis:
    hybrid_rrf should outperform either bm25_only or vector_only alone.
    This is the core thesis of the project — the eval harness validates
    it. Expected: +10-20% MRR over best single-method retrieval.

Tunable options:
    top_k (default 100):
        Number of results to return per retrieval method before fusion.
    rrf_k (default 60):
        RRF constant. Higher = more weight to lower-ranked results.
        Standard value in IR literature. Rarely needs tuning.

Open questions (see docs/plan/experiments.md):
    - EXP-004: Do BM25 field weights (file_path 2.0x, summary 1.5x) help?
    - EXP-010: Does SQLite retrieval quality match Azure AI Search?

Design doc: docs/plan/search-retrieval.md
"""

from __future__ import annotations

import sqlite3
import struct
import time
from dataclasses import dataclass, field
from typing import Any

from codesearch.models import Chunk, ChunkMetadata
from codesearch.search.base import ScoredChunk


def _serialize_f32(vec: list[float]) -> bytes:
    """Pack a list of floats into a compact little-endian float32 blob."""
    return struct.pack(f"<{len(vec)}f", *vec)


def _row_to_chunk(row: sqlite3.Row | dict[str, Any]) -> Chunk:
    """Build a Chunk from a database row."""
    import json

    if isinstance(row, sqlite3.Row):
        d = dict(row)
    else:
        d = row

    imports_raw = d.get("imports")
    if isinstance(imports_raw, str):
        try:
            imports = json.loads(imports_raw)
        except (json.JSONDecodeError, TypeError):
            imports = []
    else:
        imports = imports_raw or []

    metadata = ChunkMetadata(
        parent_scope=d.get("parent_scope", ""),
        node_type=d.get("node_type", ""),
        imports=imports,
    )

    return Chunk(
        chunk_id=d["chunk_id"],
        repo_id=d["repo_id"],
        file_path=d["file_path"],
        language=d.get("language", ""),
        content=d["content"],
        start_line=d.get("start_line", 0),
        end_line=d.get("end_line", 0),
        token_count=d.get("token_count", 0),
        content_hash=d.get("content_hash", ""),
        metadata=metadata,
    )


# ---------------------------------------------------------------------------
# RRF implementation
# ---------------------------------------------------------------------------

def reciprocal_rank_fusion(
    ranked_lists: list[list[tuple[str, float]]],
    k: int = 60,
    top_n: int = 100,
) -> list[tuple[str, float]]:
    """Fuse multiple ranked lists using Reciprocal Rank Fusion.

    Each input list is ``[(chunk_id, original_score), ...]`` sorted by rank
    (best first).  The RRF score for document *d* is:

        RRF(d) = Σ  1 / (k + rank_i)

    where *rank_i* is the **1-based** position in ranked list *i*.

    Parameters
    ----------
    ranked_lists:
        One list per retrieval system.
    k:
        RRF damping constant.  Default 60 (Cormack et al., Azure default).
    top_n:
        Number of results to return after fusion.
    """
    fused_scores: dict[str, float] = {}
    for ranked_list in ranked_lists:
        for rank_0, (chunk_id, _score) in enumerate(ranked_list):
            rrf_contribution = 1.0 / (k + rank_0 + 1)  # 1-based rank
            fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + rrf_contribution

    fused = sorted(fused_scores.items(), key=lambda x: x[1], reverse=True)
    return fused[:top_n]


def _source_label(
    chunk_id: str,
    bm25_ids: set[str],
    vector_ids: set[str],
    summary_ids: set[str] | None = None,
) -> str:
    """Produce a human-readable attribution label for a fused result."""
    parts: list[str] = []
    if chunk_id in bm25_ids:
        parts.append("bm25")
    if chunk_id in vector_ids:
        parts.append("vector")
    if summary_ids and chunk_id in summary_ids:
        parts.append("summary_vector")
    return "+".join(parts) if parts else "unknown"


# ---------------------------------------------------------------------------
# SQLiteRetriever
# ---------------------------------------------------------------------------

class SQLiteRetriever:
    """Hybrid retriever backed by SQLite FTS5 + sqlite-vec.

    Supports four strategy modes selected via ``strategy_id``:
      - ``sqlite_bm25_only``           — FTS5 BM25 only
      - ``sqlite_vector_only``         — sqlite-vec cosine only
      - ``sqlite_hybrid_rrf``          — BM25 + content_vector, fused via RRF
      - ``sqlite_hybrid_rrf_summary``  — BM25 + content_vector + summary_vector
    """

    def __init__(
        self,
        db_path: str,
        strategy_id: str = "sqlite_hybrid_rrf",
        rrf_k: int = 60,
    ) -> None:
        self.strategy_id = strategy_id
        self.db_path = db_path
        self.rrf_k = rrf_k
        self._conn: sqlite3.Connection | None = None

    # -- connection management ------------------------------------------------

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            self._conn = conn
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    # -- public API -----------------------------------------------------------

    def retrieve(
        self,
        query: str,
        query_vector: list[float] | None = None,
        *,
        top_k: int = 100,
        repo_id: str | None = None,
        language: str | None = None,
        config: dict | None = None,
    ) -> list[ScoredChunk]:
        """Run retrieval according to ``self.strategy_id``."""
        t0 = time.perf_counter()
        conn = self._get_conn()

        bm25_results: list[tuple[str, float]] = []
        vector_results: list[tuple[str, float]] = []
        summary_results: list[tuple[str, float]] = []

        need_bm25 = self.strategy_id in (
            "sqlite_bm25_only",
            "sqlite_hybrid_rrf",
            "sqlite_hybrid_rrf_summary",
        )
        need_vector = self.strategy_id in (
            "sqlite_vector_only",
            "sqlite_hybrid_rrf",
            "sqlite_hybrid_rrf_summary",
        )
        need_summary = self.strategy_id == "sqlite_hybrid_rrf_summary"

        if need_bm25:
            bm25_results = self.bm25_search(
                conn, query, top_k=top_k, repo_id=repo_id, language=language,
            )

        if need_vector:
            if query_vector is None:
                raise ValueError(
                    f"query_vector is required for strategy {self.strategy_id}"
                )
            vector_results = self.vector_search(
                conn, query_vector, field_name="content_vector",
                top_k=top_k, repo_id=repo_id, language=language,
            )

        if need_summary:
            if query_vector is None:
                raise ValueError(
                    f"query_vector is required for strategy {self.strategy_id}"
                )
            summary_results = self.vector_search(
                conn, query_vector, field_name="summary_vector",
                top_k=top_k, repo_id=repo_id, language=language,
            )

        # Fuse or pass through
        if self.strategy_id == "sqlite_bm25_only":
            fused = bm25_results
        elif self.strategy_id == "sqlite_vector_only":
            fused = vector_results
        else:
            lists_to_fuse: list[list[tuple[str, float]]] = []
            if bm25_results:
                lists_to_fuse.append(bm25_results)
            if vector_results:
                lists_to_fuse.append(vector_results)
            if summary_results:
                lists_to_fuse.append(summary_results)
            fused = reciprocal_rank_fusion(lists_to_fuse, k=self.rrf_k, top_n=top_k)

        retrieve_ms = (time.perf_counter() - t0) * 1000

        # Hydrate chunks from the DB
        chunk_ids = [cid for cid, _ in fused]
        chunks_map = self._load_chunks(conn, chunk_ids)

        bm25_ids = {cid for cid, _ in bm25_results}
        vector_ids = {cid for cid, _ in vector_results}
        summary_ids = {cid for cid, _ in summary_results} if summary_results else None

        scored: list[ScoredChunk] = []
        for cid, score in fused:
            chunk = chunks_map.get(cid)
            if chunk is None:
                continue
            scored.append(
                ScoredChunk(
                    chunk=chunk,
                    score=score,
                    source=_source_label(cid, bm25_ids, vector_ids, summary_ids),
                    retrieval_score=score,
                    retrieve_ms=retrieve_ms,
                )
            )

        return scored

    # -- BM25 via FTS5 -------------------------------------------------------

    @staticmethod
    def bm25_search(
        conn: sqlite3.Connection,
        query: str,
        *,
        top_k: int = 100,
        repo_id: str | None = None,
        language: str | None = None,
    ) -> list[tuple[str, float]]:
        """Full-text search via FTS5 with BM25 scoring.

        Column weights: content=1.0, file_path=2.0, parent_scope=0.5.
        """
        # FTS5 MATCH query — escape double-quotes, join words with OR
        # for natural language queries (FTS5 defaults to implicit AND
        # which is too restrictive for retrieval)
        safe_query = query.replace('"', '""')
        words = safe_query.split()
        if len(words) > 1:
            safe_query = " OR ".join(f'"{w}"' for w in words if w)

        # Build optional metadata filter JOIN
        where_parts: list[str] = []
        params: list[Any] = [safe_query]

        if repo_id:
            where_parts.append("c.repo_id = ?")
            params.append(repo_id)
        if language:
            where_parts.append("c.language = ?")
            params.append(language)

        filter_clause = ""
        if where_parts:
            filter_clause = "AND " + " AND ".join(where_parts)

        # bm25() column weights follow FTS5 searchable column order:
        #   content (1.0), file_path (2.0), parent_scope (0.5)
        # (chunk_id is UNINDEXED so excluded from bm25 weights)
        # bm25() returns *negative* scores (lower = better), so we
        # negate to get a positive score where higher = better.
        sql = f"""
            SELECT fts.chunk_id, -bm25(chunks_fts, 1.0, 2.0, 0.5) AS score
            FROM chunks_fts fts
            JOIN chunks c ON c.chunk_id = fts.chunk_id
            WHERE chunks_fts MATCH ?
            {filter_clause}
            ORDER BY score DESC
            LIMIT ?
        """
        params.append(top_k)

        try:
            rows = conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            # FTS5 MATCH can fail on malformed queries — return empty
            return []

        return [(row["chunk_id"], row["score"]) for row in rows]

    # -- Vector search via sqlite-vec ----------------------------------------

    @staticmethod
    def vector_search(
        conn: sqlite3.Connection,
        query_vector: list[float],
        field_name: str = "content_vector",
        *,
        top_k: int = 100,
        repo_id: str | None = None,
        language: str | None = None,
    ) -> list[tuple[str, float]]:
        """Brute-force cosine similarity over stored BLOB vectors.

        Scans all vectors for the given field_name in chunk_vectors,
        computes cosine similarity, and returns the top-k results.
        Supports optional repo_id and language post-filtering.
        """
        # Load all vectors for this field
        sql = """
            SELECT cv.chunk_id, cv.vector
            FROM chunk_vectors cv
            WHERE cv.field_name = ?
        """
        rows = conn.execute(sql, [field_name]).fetchall()
        if not rows:
            return []

        # Compute cosine similarity for each
        import math

        q_norm = math.sqrt(sum(x * x for x in query_vector))
        if q_norm == 0:
            return []

        scored: list[tuple[str, float]] = []
        for row in rows:
            cid = row["chunk_id"]
            blob = row["vector"]
            n_floats = len(blob) // 4
            vec = list(struct.unpack(f"<{n_floats}f", blob))

            dot = sum(a * b for a, b in zip(query_vector, vec))
            v_norm = math.sqrt(sum(x * x for x in vec))
            if v_norm == 0:
                continue
            similarity = dot / (q_norm * v_norm)
            scored.append((cid, similarity))

        # Sort by similarity descending
        scored.sort(key=lambda x: x[1], reverse=True)

        # Post-filter if needed
        if repo_id or language:
            filtered: list[tuple[str, float]] = []
            for cid, sim in scored:
                meta = conn.execute(
                    "SELECT repo_id, language FROM chunks WHERE chunk_id = ?", [cid]
                ).fetchone()
                if meta is None:
                    continue
                if repo_id and meta["repo_id"] != repo_id:
                    continue
                if language and meta["language"] != language:
                    continue
                filtered.append((cid, sim))
                if len(filtered) >= top_k:
                    break
            return filtered

        return scored[:top_k]

    # -- Hydration ------------------------------------------------------------

    @staticmethod
    def _load_chunks(
        conn: sqlite3.Connection,
        chunk_ids: list[str],
    ) -> dict[str, Chunk]:
        """Load full Chunk objects for a list of IDs."""
        if not chunk_ids:
            return {}

        placeholders = ", ".join("?" for _ in chunk_ids)
        sql = f"SELECT * FROM chunks WHERE chunk_id IN ({placeholders})"
        rows = conn.execute(sql, chunk_ids).fetchall()
        return {row["chunk_id"]: _row_to_chunk(row) for row in rows}
