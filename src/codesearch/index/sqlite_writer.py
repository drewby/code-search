"""SQLite index writer — full-text search via FTS5, vector storage as BLOB.

Purpose:
    Local-only index backend. Stores chunks, metadata, and embedding
    vectors in a single SQLite file. Provides BM25 text search via FTS5
    and vector storage as struct-packed BLOBs. Eliminates all Azure
    dependencies for local experimentation.

Hypothesis:
    SQLite FTS5 BM25 and brute-force vector search produce comparable
    retrieval quality to Azure AI Search for datasets under 100K chunks.
    Quality parity is validated via EXP-010 (target: ≤5% MRR delta).

Capacity:
    Comfortable up to ~100K chunks. Vector search is O(n) brute-force,
    not HNSW. See the vector sizing table in the ingestion pipeline doc
    § 4.9 for storage estimates by enrichment configuration.

Tunable options:
    db_path (default "./data/codesearch.db"):
        Path to the SQLite database file.
    batch_size (default 500):
        Documents accumulated before flushing to disk.

Design doc: docs/plan/ingestion-pipeline.md § 13.3 (SQLiteIndexWriter)
"""

from __future__ import annotations

import json
import logging
import sqlite3
import struct
from pathlib import Path

from codesearch.index.base import IndexWriterMetrics
from codesearch.models import Chunk, Enrichment, IndexConfig

log = logging.getLogger(__name__)


def _serialize_vector(vector: list[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


def _deserialize_vector(data: bytes) -> list[float]:
    count = len(data) // 4
    return list(struct.unpack(f"{count}f", data))


class SQLiteIndexWriter:
    """Index writer backed by SQLite with FTS5 for text search."""

    strategy_id = "sqlite"

    def __init__(self, config: IndexConfig | dict | None = None):
        if isinstance(config, IndexConfig):
            db_path = config.db_path
        elif isinstance(config, dict):
            db_path = config.get("db_path", "./data/codesearch.db")
        else:
            db_path = "./data/codesearch.db"

        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.metrics = IndexWriterMetrics()
        self._batch: list[tuple[Chunk, list[Enrichment], dict[str, list[float]]]] = []
        self._batch_size = 500
        self._config_hash: str = ""  # Set by pipeline before writing
        self._ensure_schema()

    # ------------------------------------------------------------------
    # Schema
    # ------------------------------------------------------------------

    def _ensure_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript("""
            CREATE TABLE IF NOT EXISTS chunks (
                chunk_id        TEXT PRIMARY KEY,
                repo_id         TEXT NOT NULL,
                file_path       TEXT NOT NULL,
                language        TEXT NOT NULL,
                content         TEXT NOT NULL,
                start_line      INTEGER NOT NULL,
                end_line        INTEGER NOT NULL,
                token_count     INTEGER NOT NULL,
                content_hash    TEXT NOT NULL,
                config_hash     TEXT DEFAULT '',
                parent_scope    TEXT DEFAULT '',
                node_type       TEXT DEFAULT '',
                imports         TEXT DEFAULT '[]',
                indexed_at      TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_chunks_repo_file
                ON chunks(repo_id, file_path);

            CREATE INDEX IF NOT EXISTS idx_chunks_content_hash
                ON chunks(content_hash);

            CREATE TABLE IF NOT EXISTS chunk_vectors (
                chunk_id    TEXT NOT NULL,
                field_name  TEXT NOT NULL,
                vector      BLOB NOT NULL,
                PRIMARY KEY (chunk_id, field_name),
                FOREIGN KEY (chunk_id) REFERENCES chunks(chunk_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS chunk_enrichments (
                chunk_id         TEXT NOT NULL,
                enrichment_type  TEXT NOT NULL,
                field_name       TEXT NOT NULL,
                text             TEXT NOT NULL,
                language         TEXT NOT NULL,
                model_id         TEXT NOT NULL,
                enrichment_version TEXT NOT NULL,
                cache_key        TEXT NOT NULL,
                PRIMARY KEY (chunk_id, enrichment_type, language),
                FOREIGN KEY (chunk_id) REFERENCES chunks(chunk_id) ON DELETE CASCADE
            );
        """)

        # FTS5 virtual table for full-text search
        cur.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                chunk_id UNINDEXED,
                content,
                file_path,
                parent_scope,
                content='chunks',
                content_rowid='rowid',
                tokenize='porter'
            )
        """)

        # Triggers to keep FTS in sync
        cur.executescript("""
            CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
                INSERT INTO chunks_fts(rowid, chunk_id, content, file_path, parent_scope)
                VALUES (new.rowid, new.chunk_id, new.content, new.file_path, new.parent_scope);
            END;

            CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
                INSERT INTO chunks_fts(chunks_fts, rowid, chunk_id, content, file_path, parent_scope)
                VALUES ('delete', old.rowid, old.chunk_id, old.content, old.file_path, old.parent_scope);
            END;

            CREATE TRIGGER IF NOT EXISTS chunks_au AFTER UPDATE ON chunks BEGIN
                INSERT INTO chunks_fts(chunks_fts, rowid, chunk_id, content, file_path, parent_scope)
                VALUES ('delete', old.rowid, old.chunk_id, old.content, old.file_path, old.parent_scope);
                INSERT INTO chunks_fts(rowid, chunk_id, content, file_path, parent_scope)
                VALUES (new.rowid, new.chunk_id, new.content, new.file_path, new.parent_scope);
            END;
        """)
        # Migrate existing DBs: add config_hash column if missing
        try:
            self.conn.execute("SELECT config_hash FROM chunks LIMIT 1")
        except sqlite3.OperationalError:
            self.conn.execute("ALTER TABLE chunks ADD COLUMN config_hash TEXT DEFAULT ''")
        self.conn.commit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def chunk_exists_with_config(self, chunk_id: str, config_hash: str) -> bool:
        """Check if a chunk already exists with the same config hash (embeddings still valid)."""
        cur = self.conn.execute(
            "SELECT 1 FROM chunks WHERE chunk_id = ? AND config_hash = ?",
            (chunk_id, config_hash),
        )
        return cur.fetchone() is not None

    def add(self, chunk: Chunk, enrichments: list[Enrichment], vectors: dict[str, list[float]]) -> None:
        self._batch.append((chunk, enrichments, vectors))
        if len(self._batch) >= self._batch_size:
            self.flush()

    def delete_by_file(self, repo_id: str, file_path: str) -> None:
        cur = self.conn.cursor()
        # Delete vectors and enrichments first (cascade should handle, but be explicit)
        cur.execute(
            "DELETE FROM chunk_vectors WHERE chunk_id IN "
            "(SELECT chunk_id FROM chunks WHERE repo_id = ? AND file_path = ?)",
            (repo_id, file_path),
        )
        cur.execute(
            "DELETE FROM chunk_enrichments WHERE chunk_id IN "
            "(SELECT chunk_id FROM chunks WHERE repo_id = ? AND file_path = ?)",
            (repo_id, file_path),
        )
        cur.execute(
            "DELETE FROM chunks WHERE repo_id = ? AND file_path = ?",
            (repo_id, file_path),
        )
        deleted = cur.rowcount
        self.conn.commit()
        self.metrics.docs_deleted += deleted

    def flush(self) -> None:
        if not self._batch:
            return

        cur = self.conn.cursor()
        try:
            for chunk, enrichments, vectors in self._batch:
                # Upsert chunk
                cur.execute("""
                    INSERT INTO chunks (
                        chunk_id, repo_id, file_path, language, content,
                        start_line, end_line, token_count, content_hash,
                        config_hash, parent_scope, node_type, imports
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chunk_id) DO UPDATE SET
                        content = excluded.content,
                        start_line = excluded.start_line,
                        end_line = excluded.end_line,
                        token_count = excluded.token_count,
                        content_hash = excluded.content_hash,
                        config_hash = excluded.config_hash,
                        parent_scope = excluded.parent_scope,
                        node_type = excluded.node_type,
                        imports = excluded.imports,
                        indexed_at = datetime('now')
                """, (
                    chunk.chunk_id, chunk.repo_id, chunk.file_path, chunk.language,
                    chunk.content, chunk.start_line, chunk.end_line, chunk.token_count,
                    chunk.content_hash, self._config_hash, chunk.metadata.parent_scope,
                    chunk.metadata.node_type, json.dumps(chunk.metadata.imports),
                ))

                # Upsert vectors
                for field_name, vector in vectors.items():
                    cur.execute("""
                        INSERT INTO chunk_vectors (chunk_id, field_name, vector)
                        VALUES (?, ?, ?)
                        ON CONFLICT(chunk_id, field_name) DO UPDATE SET
                            vector = excluded.vector
                    """, (chunk.chunk_id, field_name, _serialize_vector(vector)))

                # Upsert enrichments
                for enrichment in enrichments:
                    cur.execute("""
                        INSERT INTO chunk_enrichments (
                            chunk_id, enrichment_type, field_name, text,
                            language, model_id, enrichment_version, cache_key
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(chunk_id, enrichment_type, language) DO UPDATE SET
                            field_name = excluded.field_name,
                            text = excluded.text,
                            model_id = excluded.model_id,
                            enrichment_version = excluded.enrichment_version,
                            cache_key = excluded.cache_key
                    """, (
                        enrichment.chunk_id, enrichment.enrichment_type,
                        enrichment.field_name, enrichment.text,
                        enrichment.language, enrichment.model_id,
                        enrichment.enrichment_version, enrichment.cache_key,
                    ))

                self.metrics.docs_written += 1

            self.conn.commit()
        except Exception:
            self.conn.rollback()
            self.metrics.docs_failed += len(self._batch)
            raise
        finally:
            self._batch = []

    def close(self) -> None:
        self.flush()
        self.conn.close()

    # ------------------------------------------------------------------
    # Query helpers (used by retrieval, not the pipeline)
    # ------------------------------------------------------------------

    def search_fts(self, query: str, limit: int = 20) -> list[dict]:
        """BM25 full-text search via FTS5."""
        cur = self.conn.cursor()
        cur.execute("""
            SELECT c.chunk_id, c.repo_id, c.file_path, c.language,
                   c.content, c.start_line, c.end_line,
                   rank AS score
            FROM chunks_fts
            JOIN chunks c ON chunks_fts.chunk_id = c.chunk_id
            WHERE chunks_fts MATCH ?
            ORDER BY rank
            LIMIT ?
        """, (query, limit))
        columns = [desc[0] for desc in cur.description]
        return [dict(zip(columns, row)) for row in cur.fetchall()]

    def get_chunk_count(self) -> int:
        cur = self.conn.cursor()
        cur.execute("SELECT COUNT(*) FROM chunks")
        return cur.fetchone()[0]
