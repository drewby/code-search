"""SQLite metadata store — repos, enrichment_cache, chunk_cache, indexing_runs.

Schema auto-created on first use. Implements the MetadataStore protocol.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

log = logging.getLogger(__name__)


class MetadataStore(Protocol):
    """Protocol for metadata persistence (SQLite or PostgreSQL)."""

    def upsert_repo(self, repo_id: str, url: str, branch: str, sha: str) -> None: ...
    def get_last_indexed_sha(self, repo_id: str) -> str | None: ...
    def get_cached_embedding(self, cache_key: str, model_id: str) -> list[float] | None: ...
    def cache_embedding(self, cache_key: str, model_id: str, vector: list[float]) -> None: ...
    def get_cached_enrichment(self, cache_key: str) -> dict | None: ...
    def cache_enrichment(self, cache_key: str, enrichment: dict) -> None: ...
    def record_indexing_run(self, run: dict) -> None: ...


class SQLiteMetadataStore:
    """SQLite-backed metadata store for local mode."""

    def __init__(self, db_path: str = "./data/codesearch_meta.db"):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self._ensure_schema()

    def _ensure_schema(self) -> None:
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS repos (
                repo_id          TEXT PRIMARY KEY,
                url              TEXT NOT NULL,
                branch           TEXT NOT NULL DEFAULT 'main',
                last_indexed_sha TEXT,
                last_indexed_at  TEXT,
                status           TEXT DEFAULT 'pending'
            );

            CREATE TABLE IF NOT EXISTS enrichment_cache (
                cache_key          TEXT PRIMARY KEY,
                enrichment_type    TEXT NOT NULL,
                language           TEXT NOT NULL,
                text               TEXT NOT NULL,
                model_id           TEXT NOT NULL,
                enrichment_version TEXT NOT NULL,
                created_at         TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS chunk_cache (
                cache_key        TEXT NOT NULL,
                embedding_model  TEXT NOT NULL,
                embedding_vector BLOB NOT NULL,
                created_at       TEXT NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (cache_key, embedding_model)
            );

            CREATE TABLE IF NOT EXISTS indexing_runs (
                run_id              TEXT PRIMARY KEY,
                started_at          TEXT NOT NULL,
                completed_at        TEXT,
                status              TEXT NOT NULL DEFAULT 'running',
                repos_processed     INTEGER DEFAULT 0,
                files_processed     INTEGER DEFAULT 0,
                chunks_created      INTEGER DEFAULT 0,
                embeddings_computed INTEGER DEFAULT 0,
                embeddings_cached   INTEGER DEFAULT 0,
                errors              TEXT DEFAULT '[]',
                config_json         TEXT
            );
        """)
        self.conn.commit()

    # ------------------------------------------------------------------
    # Repos
    # ------------------------------------------------------------------

    def upsert_repo(self, repo_id: str, url: str, branch: str, sha: str) -> None:
        self.conn.execute("""
            INSERT INTO repos (repo_id, url, branch, last_indexed_sha, last_indexed_at, status)
            VALUES (?, ?, ?, ?, ?, 'indexed')
            ON CONFLICT(repo_id) DO UPDATE SET
                last_indexed_sha = excluded.last_indexed_sha,
                last_indexed_at = excluded.last_indexed_at,
                status = 'indexed'
        """, (repo_id, url, branch, sha, datetime.now(timezone.utc).isoformat()))
        self.conn.commit()

    def get_last_indexed_sha(self, repo_id: str) -> str | None:
        cur = self.conn.execute(
            "SELECT last_indexed_sha FROM repos WHERE repo_id = ?", (repo_id,)
        )
        row = cur.fetchone()
        return row[0] if row else None

    # ------------------------------------------------------------------
    # Embedding cache
    # ------------------------------------------------------------------

    def get_cached_embedding(self, cache_key: str, model_id: str) -> list[float] | None:
        cur = self.conn.execute(
            "SELECT embedding_vector FROM chunk_cache WHERE cache_key = ? AND embedding_model = ?",
            (cache_key, model_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        data = row[0]
        count = len(data) // 4
        return list(struct.unpack(f"{count}f", data))

    def cache_embedding(self, cache_key: str, model_id: str, vector: list[float]) -> None:
        blob = struct.pack(f"{len(vector)}f", *vector)
        self.conn.execute("""
            INSERT INTO chunk_cache (cache_key, embedding_model, embedding_vector)
            VALUES (?, ?, ?)
            ON CONFLICT(cache_key, embedding_model) DO UPDATE SET
                embedding_vector = excluded.embedding_vector,
                created_at = datetime('now')
        """, (cache_key, model_id, blob))
        self.conn.commit()

    # ------------------------------------------------------------------
    # Enrichment cache
    # ------------------------------------------------------------------

    def get_cached_enrichment(self, cache_key: str) -> dict | None:
        cur = self.conn.execute(
            "SELECT enrichment_type, language, text, model_id, enrichment_version "
            "FROM enrichment_cache WHERE cache_key = ?",
            (cache_key,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        return {
            "cache_key": cache_key,
            "enrichment_type": row[0],
            "language": row[1],
            "text": row[2],
            "model_id": row[3],
            "enrichment_version": row[4],
        }

    def cache_enrichment(self, cache_key: str, enrichment: dict) -> None:
        self.conn.execute("""
            INSERT INTO enrichment_cache (
                cache_key, enrichment_type, language, text, model_id, enrichment_version
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                text = excluded.text,
                model_id = excluded.model_id,
                enrichment_version = excluded.enrichment_version,
                created_at = datetime('now')
        """, (
            cache_key,
            enrichment.get("enrichment_type", ""),
            enrichment.get("language", ""),
            enrichment.get("text", ""),
            enrichment.get("model_id", ""),
            enrichment.get("enrichment_version", ""),
        ))
        self.conn.commit()

    # ------------------------------------------------------------------
    # Indexing runs
    # ------------------------------------------------------------------

    def record_indexing_run(self, run: dict) -> None:
        self.conn.execute("""
            INSERT INTO indexing_runs (
                run_id, started_at, completed_at, status,
                repos_processed, files_processed, chunks_created,
                embeddings_computed, embeddings_cached, errors
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                completed_at = excluded.completed_at,
                status = excluded.status,
                repos_processed = excluded.repos_processed,
                files_processed = excluded.files_processed,
                chunks_created = excluded.chunks_created,
                embeddings_computed = excluded.embeddings_computed,
                embeddings_cached = excluded.embeddings_cached,
                errors = excluded.errors
        """, (
            run["run_id"],
            run.get("started_at", ""),
            run.get("completed_at"),
            run.get("status", "running"),
            run.get("repos_processed", 0),
            run.get("files_processed", 0),
            run.get("chunks_created", 0),
            run.get("embeddings_computed", 0),
            run.get("embeddings_cached", 0),
            json.dumps(run.get("errors", [])),
        ))
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()
