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

    def initialize(self) -> None:
        """No-op — schema created in __init__ via _ensure_schema."""
        pass

    # ------------------------------------------------------------------
    # Server-facing methods (query_history, eval, stats)
    # ------------------------------------------------------------------

    def get_stats(self) -> dict:
        """Aggregate stats for /api/stats."""
        def _count(table: str) -> int:
            return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608

        def _safe_count(table: str) -> int:
            try:
                return _count(table)
            except Exception:
                return 0

        # Derive stats from actual schema
        # repos = distinct repo_id values in chunks
        try:
            repos = self.conn.execute(
                "SELECT COUNT(DISTINCT repo_id) FROM chunks"
            ).fetchone()[0]
        except Exception:
            repos = 0

        stats: dict = {
            "repos": repos,
            "indexing_runs": _safe_count("indexing_runs"),
            "chunk_cache": _safe_count("chunks"),
            "enrichment_cache": _safe_count("chunk_enrichments"),
            "query_history": _safe_count("query_history"),
            "eval_runs": _safe_count("eval_runs"),
        }
        return stats

    # --- Query history ---

    def save_query(self, *, query_text: str, filters_json, strategy_json,
                   top_k: int, result_count: int, results_json,
                   latency_ms: int, latency_breakdown_json) -> str:
        self._ensure_query_tables()
        import uuid as _uuid
        qid = str(_uuid.uuid4())
        self.conn.execute("""
            INSERT INTO query_history (
                query_id, query_text, filters_json, strategy_json,
                top_k, result_count, results_json,
                latency_ms, latency_breakdown_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
        """, (
            qid, query_text,
            json.dumps(filters_json) if filters_json else None,
            json.dumps(strategy_json) if strategy_json else None,
            top_k, result_count,
            json.dumps(results_json) if results_json else None,
            latency_ms,
            json.dumps(latency_breakdown_json) if latency_breakdown_json else None,
        ))
        self.conn.commit()
        return qid

    def get_query(self, query_id: str) -> dict | None:
        self._ensure_query_tables()
        cur = self.conn.execute(
            "SELECT * FROM query_history WHERE query_id = ?", (query_id,)
        )
        row = cur.fetchone()
        if row is None:
            return None
        cols = [d[0] for d in cur.description]
        d = dict(zip(cols, row))
        for k in ("filters_json", "strategy_json", "results_json", "latency_breakdown_json"):
            if d.get(k) and isinstance(d[k], str):
                d[k] = json.loads(d[k])
        return d

    def list_queries(self, *, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
        self._ensure_query_tables()
        total = self.conn.execute("SELECT COUNT(*) FROM query_history").fetchone()[0]
        cur = self.conn.execute(
            "SELECT * FROM query_history ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        for row in rows:
            for k in ("filters_json", "strategy_json"):
                if row.get(k) and isinstance(row[k], str):
                    row[k] = json.loads(row[k])
        return rows, total

    # --- Eval runs ---

    def create_eval_run(self, *, config_snapshot: dict, dataset_version: str,
                        dataset_path: str | None = None) -> str:
        self._ensure_query_tables()
        import uuid as _uuid
        rid = str(_uuid.uuid4())
        self.conn.execute("""
            INSERT INTO eval_runs (run_id, status, config_json, dataset_version, created_at)
            VALUES (?, 'running', ?, ?, datetime('now'))
        """, (rid, json.dumps(config_snapshot), dataset_version))
        self.conn.commit()
        return rid

    def complete_eval_run(self, run_id: str, *, status: str, metrics_json=None,
                          per_query_json=None, comparison_run_id=None,
                          comparison_json=None) -> None:
        self._ensure_query_tables()
        self.conn.execute("""
            UPDATE eval_runs SET status=?, metrics_json=?, per_query_json=?,
                comparison_run_id=?, comparison_json=?, completed_at=datetime('now')
            WHERE run_id=?
        """, (
            status,
            json.dumps(metrics_json) if metrics_json else None,
            json.dumps(per_query_json) if per_query_json else None,
            comparison_run_id,
            json.dumps(comparison_json) if comparison_json else None,
            run_id,
        ))
        self.conn.commit()

    def get_eval_run(self, run_id: str) -> dict | None:
        self._ensure_query_tables()
        cur = self.conn.execute("SELECT * FROM eval_runs WHERE run_id = ?", (run_id,))
        row = cur.fetchone()
        if row is None:
            return None
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))

    def list_eval_runs(self, *, limit: int = 20, offset: int = 0) -> tuple[list[dict], int]:
        self._ensure_query_tables()
        total = self.conn.execute("SELECT COUNT(*) FROM eval_runs").fetchone()[0]
        cur = self.conn.execute(
            "SELECT * FROM eval_runs ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()], total

    # --- Eval judgments ---

    def create_judgment(self, *, query_id: str, query_text: str, chunk_id: str,
                        relevance_score: int, judged_by: str) -> str:
        self._ensure_query_tables()
        import uuid as _uuid
        jid = str(_uuid.uuid4())
        self.conn.execute("""
            INSERT INTO eval_judgments (judgment_id, query_id, query_text, chunk_id,
                relevance_score, judged_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
        """, (jid, query_id, query_text, chunk_id, relevance_score, judged_by))
        self.conn.commit()
        return jid

    # --- Indexing runs (list) ---

    def list_indexing_runs(self, *, repo_id: str | None = None,
                           limit: int = 20, offset: int = 0) -> tuple[list[dict], int]:
        where = ""
        params: list = []
        if repo_id:
            where = "WHERE config_json LIKE ?"
            params.append(f"%{repo_id}%")

        total = self.conn.execute(
            f"SELECT COUNT(*) FROM indexing_runs {where}", params  # noqa: S608
        ).fetchone()[0]
        cur = self.conn.execute(
            f"SELECT * FROM indexing_runs {where} ORDER BY started_at DESC LIMIT ? OFFSET ?",  # noqa: S608
            params + [limit, offset],
        )
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
        return rows, total

    # --- Internal helpers ---

    def _ensure_query_tables(self) -> None:
        """Create server-facing tables if they don't exist."""
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS query_history (
                query_id              TEXT PRIMARY KEY,
                query_text            TEXT NOT NULL,
                filters_json          TEXT,
                strategy_json         TEXT,
                top_k                 INTEGER,
                result_count          INTEGER,
                results_json          TEXT,
                latency_ms            INTEGER,
                latency_breakdown_json TEXT,
                created_at            TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS eval_runs (
                run_id            TEXT PRIMARY KEY,
                status            TEXT NOT NULL DEFAULT 'running',
                config_json       TEXT,
                dataset_version   TEXT,
                metrics_json      TEXT,
                per_query_json    TEXT,
                comparison_run_id TEXT,
                comparison_json   TEXT,
                created_at        TEXT NOT NULL,
                completed_at      TEXT
            );

            CREATE TABLE IF NOT EXISTS eval_judgments (
                judgment_id     TEXT PRIMARY KEY,
                query_id        TEXT NOT NULL,
                query_text      TEXT NOT NULL,
                chunk_id        TEXT NOT NULL,
                relevance_score INTEGER NOT NULL,
                judged_by       TEXT NOT NULL,
                created_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS experiments (
                experiment_id   TEXT PRIMARY KEY,
                name            TEXT NOT NULL,
                hypothesis      TEXT NOT NULL,
                changes         TEXT NOT NULL,
                config_json     TEXT NOT NULL,
                baseline_run_id TEXT,
                eval_run_id     TEXT,
                status          TEXT NOT NULL DEFAULT 'pending',
                outcome         TEXT,
                metrics_json    TEXT,
                baseline_metrics_json TEXT,
                created_at      TEXT NOT NULL,
                completed_at    TEXT
            );
        """)

    # --- Experiments ---

    def create_experiment(self, *, name: str, hypothesis: str, changes: str,
                          config: dict, baseline_run_id: str | None = None) -> str:
        self._ensure_query_tables()
        import uuid as _uuid
        eid = str(_uuid.uuid4())
        self.conn.execute("""
            INSERT INTO experiments (experiment_id, name, hypothesis, changes, config_json,
                baseline_run_id, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'pending', datetime('now'))
        """, (eid, name, hypothesis, changes, json.dumps(config), baseline_run_id))
        self.conn.commit()
        return eid

    def complete_experiment(self, experiment_id: str, *, status: str,
                            eval_run_id: str | None = None, outcome: str | None = None,
                            metrics: dict | None = None,
                            baseline_metrics: dict | None = None) -> None:
        self._ensure_query_tables()
        self.conn.execute("""
            UPDATE experiments SET status=?, eval_run_id=?, outcome=?,
                metrics_json=?, baseline_metrics_json=?, completed_at=datetime('now')
            WHERE experiment_id=?
        """, (
            status, eval_run_id, outcome,
            json.dumps(metrics) if metrics else None,
            json.dumps(baseline_metrics) if baseline_metrics else None,
            experiment_id,
        ))
        self.conn.commit()

    def list_experiments(self, *, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
        self._ensure_query_tables()
        total = self.conn.execute("SELECT COUNT(*) FROM experiments").fetchone()[0]
        cur = self.conn.execute(
            "SELECT * FROM experiments ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()], total

    def get_experiment(self, experiment_id: str) -> dict | None:
        self._ensure_query_tables()
        cur = self.conn.execute("SELECT * FROM experiments WHERE experiment_id = ?", (experiment_id,))
        row = cur.fetchone()
        if row is None:
            return None
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))

    def close(self) -> None:
        self.conn.close()
