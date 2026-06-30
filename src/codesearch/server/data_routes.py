"""Data exploration routes — chunk browsing and index stats."""

from __future__ import annotations

import math
import sqlite3
import struct
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

router = APIRouter()


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class ChunkListItem(BaseModel):
    chunk_id: str
    repo_id: str
    file_path: str
    language: str
    content: str
    start_line: int
    end_line: int
    token_count: int | None = None
    content_hash: str | None = None
    parent_scope: str | None = None
    node_type: str | None = None


class ChunksListResponse(BaseModel):
    chunks: list[ChunkListItem]
    total: int


class FacetsResponse(BaseModel):
    repos: list[str]
    languages: list[str]
    node_types: list[str]


class VectorStats(BaseModel):
    dimensions: int
    norm: float


class ChunkDetailResponse(BaseModel):
    chunk_id: str
    repo_id: str
    file_path: str
    language: str
    content: str
    start_line: int
    end_line: int
    token_count: int | None = None
    content_hash: str | None = None
    parent_scope: str | None = None
    node_type: str | None = None
    imports: list[str] = []
    vector_stats: VectorStats | None = None
    enrichments: list[dict] = []


# ---------------------------------------------------------------------------
# GET /api/chunks — paginated chunk browser
# ---------------------------------------------------------------------------

@router.get("/chunks/facets", response_model=FacetsResponse)
async def list_chunk_facets(request: Request):
    """Return distinct filterable values available in the chunks table."""
    db_conn = _get_index_conn(request)
    if db_conn is None:
        return FacetsResponse(repos=[], languages=[], node_types=[])

    try:
        repos = [r[0] for r in db_conn.execute("SELECT DISTINCT repo_id FROM chunks ORDER BY repo_id").fetchall()]
        languages = [r[0] for r in db_conn.execute("SELECT DISTINCT language FROM chunks ORDER BY language").fetchall()]
        node_types = [
            r[0] for r in db_conn.execute(
                "SELECT DISTINCT node_type FROM chunks WHERE node_type IS NOT NULL ORDER BY node_type"
            ).fetchall()
        ]
    except Exception:
        return FacetsResponse(repos=[], languages=[], node_types=[])

    return FacetsResponse(repos=repos, languages=languages, node_types=node_types)


@router.get("/chunks", response_model=ChunksListResponse)
async def list_chunks(
    request: Request,
    limit: int = Query(25, ge=1, le=200),
    offset: int = Query(0, ge=0),
    repo: str | None = Query(None, description="Filter by repo_id"),
    language: str | None = Query(None, description="Filter by language"),
    file_path: str | None = Query(None, description="Filter by file path (prefix match)"),
    node_type: str | None = Query(None, description="Filter by node_type (exact match)"),
):
    db_conn = _get_index_conn(request)
    if db_conn is None:
        return ChunksListResponse(chunks=[], total=0)

    where_clauses: list[str] = []
    params: list[Any] = []

    if repo:
        values = [v.strip() for v in repo.split(",") if v.strip()]
        if len(values) == 1:
            where_clauses.append("repo_id = ?")
            params.append(values[0])
        else:
            placeholders = ",".join("?" * len(values))
            where_clauses.append(f"repo_id IN ({placeholders})")
            params.extend(values)
    if language:
        values = [v.strip() for v in language.split(",") if v.strip()]
        if len(values) == 1:
            where_clauses.append("language = ?")
            params.append(values[0])
        else:
            placeholders = ",".join("?" * len(values))
            where_clauses.append(f"language IN ({placeholders})")
            params.extend(values)
    if file_path:
        where_clauses.append("file_path LIKE ?")
        params.append(f"{file_path}%")
    if node_type:
        values = [v.strip() for v in node_type.split(",") if v.strip()]
        if len(values) == 1:
            where_clauses.append("node_type = ?")
            params.append(values[0])
        else:
            placeholders = ",".join("?" * len(values))
            where_clauses.append(f"node_type IN ({placeholders})")
            params.extend(values)

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    try:
        total = db_conn.execute(
            f"SELECT COUNT(*) FROM chunks {where_sql}", params  # noqa: S608
        ).fetchone()[0]

        cur = db_conn.execute(
            f"SELECT chunk_id, repo_id, file_path, language, content, start_line, end_line, "  # noqa: S608
            f"token_count, content_hash, parent_scope, node_type "
            f"FROM chunks {where_sql} ORDER BY repo_id, file_path, start_line LIMIT ? OFFSET ?",
            params + [limit, offset],
        )
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
        chunks = [ChunkListItem(**dict(zip(cols, row))) for row in rows]
    except Exception:
        return ChunksListResponse(chunks=[], total=0)

    return ChunksListResponse(chunks=chunks, total=total)


# ---------------------------------------------------------------------------
# GET /api/chunks/{chunk_id} — single chunk detail with vector stats
# ---------------------------------------------------------------------------

@router.get("/chunks/{chunk_id}", response_model=ChunkDetailResponse)
async def get_chunk_detail(request: Request, chunk_id: str):
    db_conn = _get_index_conn(request)
    if db_conn is None:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "No index database available"})

    try:
        cur = db_conn.execute(
            "SELECT chunk_id, repo_id, file_path, language, content, start_line, end_line, "
            "token_count, content_hash, parent_scope, node_type, imports FROM chunks WHERE chunk_id = ?",
            (chunk_id,),
        )
        row = cur.fetchone()
    except Exception:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Chunk {chunk_id} not found"})

    if row is None:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Chunk {chunk_id} not found"})

    cols = [d[0] for d in cur.description]
    data = dict(zip(cols, row))

    # Parse imports
    imports_raw = data.pop("imports", "[]")
    try:
        import json
        imports = json.loads(imports_raw) if imports_raw else []
    except Exception:
        imports = []

    # Get vector stats
    vector_stats = None
    try:
        vec_cur = db_conn.execute(
            "SELECT vector FROM chunk_vectors WHERE chunk_id = ? LIMIT 1", (chunk_id,)
        )
        vec_row = vec_cur.fetchone()
        if vec_row:
            blob = vec_row[0]
            count = len(blob) // 4
            vec = struct.unpack(f"{count}f", blob)
            norm = math.sqrt(sum(x * x for x in vec))
            vector_stats = VectorStats(dimensions=count, norm=round(norm, 6))
    except Exception:
        pass

    # Get enrichments
    enrichments: list[dict] = []
    try:
        enr_cur = db_conn.execute(
            "SELECT enrichment_type, field_name, text, model_id FROM chunk_enrichments WHERE chunk_id = ?",
            (chunk_id,),
        )
        for erow in enr_cur.fetchall():
            enrichments.append({
                "type": erow[0],
                "field": erow[1],
                "text": erow[2][:200],
                "model": erow[3],
            })
    except Exception:
        pass

    return ChunkDetailResponse(
        **data,
        imports=imports,
        vector_stats=vector_stats,
        enrichments=enrichments,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_index_conn(request: Request) -> sqlite3.Connection | None:
    """Get a connection to the index SQLite database."""
    cfg = request.app.state.config
    if cfg is None:
        return None

    db_path = getattr(cfg.index, "db_path", None) if hasattr(cfg, "index") else None
    if db_path is None:
        db_path = "./data/codesearch.db"

    from pathlib import Path
    if not Path(db_path).exists():
        return None

    try:
        conn = sqlite3.connect(db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn
    except Exception:
        return None
