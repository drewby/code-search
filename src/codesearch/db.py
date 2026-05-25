"""PostgreSQL metadata store for the code search platform.

Implements the MetadataStore protocol with connection pooling,
parameterized queries, and auto-migration via CREATE TABLE IF NOT EXISTS.
"""

from __future__ import annotations

import json
import logging
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# MetadataStore protocol — same interface that SQLiteMetadataStore implements
# ---------------------------------------------------------------------------


@runtime_checkable
class MetadataStore(Protocol):
    """Protocol for metadata storage backends (PostgreSQL, SQLite)."""

    def initialize(self) -> None:
        """Create tables if they don't exist."""
        ...

    # -- repos --
    def upsert_repo(
        self,
        repo_id: str,
        url: str,
        branch: str,
        label: str | None = None,
    ) -> None: ...

    def get_repo(self, repo_id: str) -> dict[str, Any] | None: ...

    def list_repos(self) -> list[dict[str, Any]]: ...

    def update_repo_status(
        self,
        repo_id: str,
        status: str,
        last_indexed_sha: str | None = None,
    ) -> None: ...

    # -- indexing runs --
    def create_indexing_run(
        self, repo_id: str, config_snapshot: dict
    ) -> str: ...

    def complete_indexing_run(
        self,
        run_id: str,
        *,
        status: str = "completed",
        files_processed: int = 0,
        files_skipped: int = 0,
        files_errored: int = 0,
        chunks_created: int = 0,
        embeddings_computed: int = 0,
        embeddings_cached: int = 0,
        cost_estimate: float = 0.0,
        error_message: str | None = None,
    ) -> None: ...

    def list_indexing_runs(
        self,
        repo_id: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]: ...

    # -- enrichment cache --
    def get_enrichment_cache(self, cache_key: str) -> dict[str, Any] | None: ...

    def set_enrichment_cache(
        self,
        cache_key: str,
        enrichment_type: str,
        language: str,
        text: str,
        model_id: str,
        enrichment_version: str,
    ) -> None: ...

    # -- chunk cache (embedding) --
    def get_chunk_cache(
        self, content_hash: str, embedding_model: str
    ) -> bytes | None: ...

    def set_chunk_cache(
        self,
        content_hash: str,
        embedding_model: str,
        embedding_vector: bytes,
    ) -> None: ...

    # -- eval runs --
    def create_eval_run(
        self,
        config_snapshot: dict,
        dataset_version: str,
        dataset_path: str | None = None,
    ) -> str: ...

    def complete_eval_run(
        self,
        run_id: str,
        *,
        status: str = "completed",
        metrics_json: dict,
        per_query_json: dict | None = None,
        comparison_run_id: str | None = None,
        comparison_json: dict | None = None,
    ) -> None: ...

    def get_eval_run(self, run_id: str) -> dict[str, Any] | None: ...

    def list_eval_runs(
        self, limit: int = 20, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]: ...

    # -- eval judgments --
    def create_judgment(
        self,
        query_id: str,
        query_text: str,
        chunk_id: str,
        relevance_score: int,
        judged_by: str,
    ) -> str: ...

    # -- query history --
    def save_query(
        self,
        query_text: str,
        filters_json: dict | None,
        strategy_json: dict | None,
        top_k: int,
        result_count: int,
        results_json: list[dict],
        latency_ms: int,
        latency_breakdown_json: dict | None = None,
    ) -> str: ...

    def get_query(self, query_id: str) -> dict[str, Any] | None: ...

    def list_queries(
        self, limit: int = 50, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]: ...

    # -- stats --
    def get_stats(self) -> dict[str, Any]: ...

    def close(self) -> None: ...


# ---------------------------------------------------------------------------
# Schema DDL — executed via CREATE TABLE IF NOT EXISTS
# ---------------------------------------------------------------------------

_SCHEMA_SQL = """\
CREATE TABLE IF NOT EXISTS repos (
    repo_id          TEXT PRIMARY KEY,
    url              TEXT NOT NULL,
    branch           TEXT NOT NULL DEFAULT 'main',
    label            TEXT,
    last_indexed_sha TEXT,
    last_indexed_at  TIMESTAMPTZ,
    status           TEXT NOT NULL DEFAULT 'new',
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS indexing_runs (
    run_id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    repo_id             TEXT NOT NULL REFERENCES repos(repo_id),
    started_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at        TIMESTAMPTZ,
    status              TEXT NOT NULL DEFAULT 'running',
    files_processed     INT DEFAULT 0,
    files_skipped       INT DEFAULT 0,
    files_errored       INT DEFAULT 0,
    chunks_created      INT DEFAULT 0,
    embeddings_computed INT DEFAULT 0,
    embeddings_cached   INT DEFAULT 0,
    cost_estimate       DECIMAL(10,4) DEFAULT 0,
    error_message       TEXT,
    config_snapshot     JSONB NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_indexing_runs_repo ON indexing_runs(repo_id);
CREATE INDEX IF NOT EXISTS idx_indexing_runs_started ON indexing_runs(started_at DESC);

CREATE TABLE IF NOT EXISTS chunk_cache (
    content_hash     TEXT NOT NULL,
    embedding_model  TEXT NOT NULL,
    embedding_vector BYTEA,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (content_hash, embedding_model)
);

CREATE TABLE IF NOT EXISTS enrichment_cache (
    cache_key          TEXT PRIMARY KEY,
    enrichment_type    TEXT NOT NULL,
    language           TEXT NOT NULL,
    text               TEXT NOT NULL,
    model_id           TEXT NOT NULL,
    enrichment_version TEXT NOT NULL,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS eval_runs (
    run_id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    config_snapshot    JSONB NOT NULL,
    dataset_version    TEXT NOT NULL,
    dataset_path       TEXT,
    metrics_json       JSONB NOT NULL DEFAULT '{}'::jsonb,
    per_query_json     JSONB,
    comparison_run_id  UUID REFERENCES eval_runs(run_id),
    comparison_json    JSONB,
    status             TEXT NOT NULL DEFAULT 'running',
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_eval_runs_created ON eval_runs(created_at DESC);

CREATE TABLE IF NOT EXISTS query_history (
    query_id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_text             TEXT NOT NULL,
    filters_json           JSONB,
    strategy_json          JSONB,
    top_k                  INT NOT NULL,
    result_count           INT NOT NULL,
    results_json           JSONB NOT NULL,
    latency_ms             INT NOT NULL,
    latency_breakdown_json JSONB,
    created_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_query_history_created ON query_history(created_at DESC);

CREATE TABLE IF NOT EXISTS eval_judgments (
    judgment_id     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_id        UUID NOT NULL REFERENCES query_history(query_id),
    query_text      TEXT NOT NULL,
    chunk_id        TEXT NOT NULL,
    relevance_score INT NOT NULL CHECK (relevance_score BETWEEN 0 AND 3),
    judged_by       TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_eval_judgments_query ON eval_judgments(query_id);
CREATE INDEX IF NOT EXISTS idx_eval_judgments_chunk ON eval_judgments(chunk_id);
"""


# ---------------------------------------------------------------------------
# PostgresMetadataStore
# ---------------------------------------------------------------------------


class PostgresMetadataStore:
    """PostgreSQL implementation of the MetadataStore protocol.

    Uses psycopg v3 with connection pooling for FastAPI (multi-request)
    and single connections for CLI usage.
    """

    def __init__(
        self,
        conninfo: str,
        *,
        min_pool_size: int = 2,
        max_pool_size: int = 10,
        use_pool: bool = True,
    ) -> None:
        self._conninfo = conninfo
        self._use_pool = use_pool
        self._pool: ConnectionPool | None = None
        self._single_conn: psycopg.Connection | None = None

        if use_pool:
            self._pool = ConnectionPool(
                conninfo,
                min_size=min_pool_size,
                max_size=max_pool_size,
                kwargs={"row_factory": dict_row},
            )
        else:
            self._single_conn = psycopg.connect(
                conninfo, row_factory=dict_row
            )

    # -- connection helpers --

    @contextmanager
    def _conn(self):
        """Yield a connection — from pool or the single connection."""
        if self._pool is not None:
            with self._pool.connection() as conn:
                yield conn
        elif self._single_conn is not None:
            yield self._single_conn
        else:
            raise RuntimeError("No database connection available")

    # -- lifecycle --

    def initialize(self) -> None:
        """Run schema auto-migration (CREATE TABLE IF NOT EXISTS)."""
        with self._conn() as conn:
            conn.execute(_SCHEMA_SQL)
            conn.commit()
        logger.info("PostgreSQL schema initialized")

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None
        if self._single_conn is not None:
            self._single_conn.close()
            self._single_conn = None

    # -- repos --

    def upsert_repo(
        self,
        repo_id: str,
        url: str,
        branch: str,
        label: str | None = None,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO repos (repo_id, url, branch, label)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (repo_id) DO UPDATE
                SET url = EXCLUDED.url,
                    branch = EXCLUDED.branch,
                    label = COALESCE(EXCLUDED.label, repos.label),
                    updated_at = now()
                """,
                (repo_id, url, branch, label),
            )
            conn.commit()

    def get_repo(self, repo_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM repos WHERE repo_id = %s", (repo_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_repos(self) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM repos ORDER BY repo_id"
            ).fetchall()
            return [dict(r) for r in rows]

    def update_repo_status(
        self,
        repo_id: str,
        status: str,
        last_indexed_sha: str | None = None,
    ) -> None:
        with self._conn() as conn:
            if last_indexed_sha is not None:
                conn.execute(
                    """
                    UPDATE repos
                    SET status = %s, last_indexed_sha = %s,
                        last_indexed_at = now(), updated_at = now()
                    WHERE repo_id = %s
                    """,
                    (status, last_indexed_sha, repo_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE repos SET status = %s, updated_at = now()
                    WHERE repo_id = %s
                    """,
                    (status, repo_id),
                )
            conn.commit()

    # -- indexing runs --

    def create_indexing_run(
        self, repo_id: str, config_snapshot: dict
    ) -> str:
        run_id = str(uuid.uuid4())
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO indexing_runs (run_id, repo_id, config_snapshot)
                VALUES (%s, %s, %s)
                """,
                (run_id, repo_id, json.dumps(config_snapshot)),
            )
            conn.commit()
        return run_id

    def complete_indexing_run(
        self,
        run_id: str,
        *,
        status: str = "completed",
        files_processed: int = 0,
        files_skipped: int = 0,
        files_errored: int = 0,
        chunks_created: int = 0,
        embeddings_computed: int = 0,
        embeddings_cached: int = 0,
        cost_estimate: float = 0.0,
        error_message: str | None = None,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE indexing_runs
                SET completed_at = now(),
                    status = %s,
                    files_processed = %s,
                    files_skipped = %s,
                    files_errored = %s,
                    chunks_created = %s,
                    embeddings_computed = %s,
                    embeddings_cached = %s,
                    cost_estimate = %s,
                    error_message = %s
                WHERE run_id = %s
                """,
                (
                    status,
                    files_processed,
                    files_skipped,
                    files_errored,
                    chunks_created,
                    embeddings_computed,
                    embeddings_cached,
                    cost_estimate,
                    error_message,
                    run_id,
                ),
            )
            conn.commit()

    def list_indexing_runs(
        self,
        repo_id: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        with self._conn() as conn:
            if repo_id:
                rows = conn.execute(
                    """
                    SELECT * FROM indexing_runs
                    WHERE repo_id = %s
                    ORDER BY started_at DESC
                    LIMIT %s OFFSET %s
                    """,
                    (repo_id, limit, offset),
                ).fetchall()
                total = conn.execute(
                    "SELECT count(*) AS cnt FROM indexing_runs WHERE repo_id = %s",
                    (repo_id,),
                ).fetchone()["cnt"]
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM indexing_runs
                    ORDER BY started_at DESC
                    LIMIT %s OFFSET %s
                    """,
                    (limit, offset),
                ).fetchall()
                total = conn.execute(
                    "SELECT count(*) AS cnt FROM indexing_runs"
                ).fetchone()["cnt"]
            return [dict(r) for r in rows], total

    # -- enrichment cache --

    def get_enrichment_cache(self, cache_key: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM enrichment_cache WHERE cache_key = %s",
                (cache_key,),
            ).fetchone()
            return dict(row) if row else None

    def set_enrichment_cache(
        self,
        cache_key: str,
        enrichment_type: str,
        language: str,
        text: str,
        model_id: str,
        enrichment_version: str,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO enrichment_cache
                    (cache_key, enrichment_type, language, text, model_id, enrichment_version)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (cache_key) DO UPDATE
                SET text = EXCLUDED.text,
                    model_id = EXCLUDED.model_id,
                    enrichment_version = EXCLUDED.enrichment_version,
                    created_at = now()
                """,
                (cache_key, enrichment_type, language, text, model_id, enrichment_version),
            )
            conn.commit()

    # -- chunk cache (embedding) --

    def get_chunk_cache(
        self, content_hash: str, embedding_model: str
    ) -> bytes | None:
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT embedding_vector FROM chunk_cache
                WHERE content_hash = %s AND embedding_model = %s
                """,
                (content_hash, embedding_model),
            ).fetchone()
            return row["embedding_vector"] if row else None

    def set_chunk_cache(
        self,
        content_hash: str,
        embedding_model: str,
        embedding_vector: bytes,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO chunk_cache (content_hash, embedding_model, embedding_vector)
                VALUES (%s, %s, %s)
                ON CONFLICT (content_hash, embedding_model) DO UPDATE
                SET embedding_vector = EXCLUDED.embedding_vector,
                    created_at = now()
                """,
                (content_hash, embedding_model, embedding_vector),
            )
            conn.commit()

    # -- eval runs --

    def create_eval_run(
        self,
        config_snapshot: dict,
        dataset_version: str,
        dataset_path: str | None = None,
    ) -> str:
        run_id = str(uuid.uuid4())
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO eval_runs
                    (run_id, config_snapshot, dataset_version, dataset_path, status)
                VALUES (%s, %s, %s, %s, 'running')
                """,
                (run_id, json.dumps(config_snapshot), dataset_version, dataset_path),
            )
            conn.commit()
        return run_id

    def complete_eval_run(
        self,
        run_id: str,
        *,
        status: str = "completed",
        metrics_json: dict,
        per_query_json: dict | None = None,
        comparison_run_id: str | None = None,
        comparison_json: dict | None = None,
    ) -> None:
        with self._conn() as conn:
            conn.execute(
                """
                UPDATE eval_runs
                SET status = %s,
                    metrics_json = %s,
                    per_query_json = %s,
                    comparison_run_id = %s,
                    comparison_json = %s
                WHERE run_id = %s
                """,
                (
                    status,
                    json.dumps(metrics_json),
                    json.dumps(per_query_json) if per_query_json else None,
                    comparison_run_id,
                    json.dumps(comparison_json) if comparison_json else None,
                    run_id,
                ),
            )
            conn.commit()

    def get_eval_run(self, run_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM eval_runs WHERE run_id = %s", (run_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_eval_runs(
        self, limit: int = 20, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM eval_runs
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """,
                (limit, offset),
            ).fetchall()
            total = conn.execute(
                "SELECT count(*) AS cnt FROM eval_runs"
            ).fetchone()["cnt"]
            return [dict(r) for r in rows], total

    # -- eval judgments --

    def create_judgment(
        self,
        query_id: str,
        query_text: str,
        chunk_id: str,
        relevance_score: int,
        judged_by: str,
    ) -> str:
        judgment_id = str(uuid.uuid4())
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO eval_judgments
                    (judgment_id, query_id, query_text, chunk_id, relevance_score, judged_by)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (judgment_id, query_id, query_text, chunk_id, relevance_score, judged_by),
            )
            conn.commit()
        return judgment_id

    # -- query history --

    def save_query(
        self,
        query_text: str,
        filters_json: dict | None,
        strategy_json: dict | None,
        top_k: int,
        result_count: int,
        results_json: list[dict],
        latency_ms: int,
        latency_breakdown_json: dict | None = None,
    ) -> str:
        query_id = str(uuid.uuid4())
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO query_history
                    (query_id, query_text, filters_json, strategy_json,
                     top_k, result_count, results_json, latency_ms,
                     latency_breakdown_json)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    query_id,
                    query_text,
                    json.dumps(filters_json) if filters_json else None,
                    json.dumps(strategy_json) if strategy_json else None,
                    top_k,
                    result_count,
                    json.dumps(results_json),
                    latency_ms,
                    json.dumps(latency_breakdown_json) if latency_breakdown_json else None,
                ),
            )
            conn.commit()
        return query_id

    def get_query(self, query_id: str) -> dict[str, Any] | None:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM query_history WHERE query_id = %s",
                (query_id,),
            ).fetchone()
            return dict(row) if row else None

    def list_queries(
        self, limit: int = 50, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT query_id, query_text, filters_json, strategy_json,
                       top_k, result_count, latency_ms, created_at
                FROM query_history
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """,
                (limit, offset),
            ).fetchall()
            total = conn.execute(
                "SELECT count(*) AS cnt FROM query_history"
            ).fetchone()["cnt"]
            return [dict(r) for r in rows], total

    # -- stats --

    def get_stats(self) -> dict[str, Any]:
        with self._conn() as conn:
            repos = conn.execute("SELECT * FROM repos ORDER BY repo_id").fetchall()
            total_repos = len(repos)
            indexed = sum(1 for r in repos if r["status"] == "indexed")
            pending = total_repos - indexed

            run_stats = conn.execute(
                """
                SELECT count(*) AS total_runs,
                       coalesce(sum(embeddings_computed), 0) AS total_emb_computed,
                       coalesce(sum(embeddings_cached), 0) AS total_emb_cached
                FROM indexing_runs
                """
            ).fetchone()

            last_run = conn.execute(
                """
                SELECT run_id, started_at FROM indexing_runs
                ORDER BY started_at DESC LIMIT 1
                """
            ).fetchone()

            eval_count = conn.execute(
                "SELECT count(*) AS cnt FROM eval_runs"
            ).fetchone()["cnt"]

            last_eval = conn.execute(
                """
                SELECT run_id, metrics_json, created_at FROM eval_runs
                ORDER BY created_at DESC LIMIT 1
                """
            ).fetchone()

            total_computed = run_stats["total_emb_computed"]
            total_cached = run_stats["total_emb_cached"]
            total_emb = total_computed + total_cached
            cache_hit_rate = (total_cached / total_emb) if total_emb > 0 else 0.0

            stats: dict[str, Any] = {
                "repos": {
                    "total": total_repos,
                    "indexed": indexed,
                    "pending": pending,
                    "repos": [dict(r) for r in repos],
                },
                "pipeline": {
                    "last_run_id": str(last_run["run_id"]) if last_run else None,
                    "last_run_at": (
                        last_run["started_at"].isoformat() if last_run else None
                    ),
                    "total_indexing_runs": run_stats["total_runs"],
                    "total_embeddings_computed": total_computed,
                    "total_embeddings_cached": total_cached,
                    "cache_hit_rate": round(cache_hit_rate, 3),
                },
                "eval": {
                    "last_eval_run_id": (
                        str(last_eval["run_id"]) if last_eval else None
                    ),
                    "last_eval_at": (
                        last_eval["created_at"].isoformat() if last_eval else None
                    ),
                    "last_mrr": (
                        last_eval["metrics_json"].get("mrr")
                        if last_eval
                        else None
                    ),
                    "last_ndcg_at_10": (
                        last_eval["metrics_json"].get("ndcg_at_10")
                        if last_eval
                        else None
                    ),
                    "total_eval_runs": eval_count,
                },
            }
            return stats
