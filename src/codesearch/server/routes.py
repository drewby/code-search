"""Search, chunk, and feedback routes."""

from __future__ import annotations

import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

router = APIRouter()


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class SearchResult(BaseModel):
    chunk_id: str
    repo_id: str
    file_path: str
    language: str
    content: str
    summary: str | None = None
    start_line: int
    end_line: int
    parent_scope: str | None = None
    node_type: str | None = None
    scores: dict[str, float] = {}
    retrieval_source: str = ""
    reranker_used: str = ""


class LatencyBreakdown(BaseModel):
    embed_ms: int = 0
    retrieve_ms: int = 0
    rerank_ms: int = 0
    total_ms: int = 0


class SearchMetadata(BaseModel):
    total_results: int
    retriever_strategy: str
    ranker_strategy: str
    backend: str = ""
    latency: LatencyBreakdown


class SearchResponse(BaseModel):
    query_id: str
    query: str
    results: list[SearchResult]
    metadata: SearchMetadata


class CompareResponse(BaseModel):
    query_id: str
    query: str
    config_a: dict
    config_b: dict
    overlap: dict | None = None


class FeedbackRequest(BaseModel):
    query_id: str
    chunk_id: str
    relevance: int = Field(..., ge=0, le=3)
    judged_by: str = Field(..., min_length=1)


class FeedbackResponse(BaseModel):
    judgment_id: str


class ChunkDetail(BaseModel):
    chunk_id: str
    repo_id: str
    file_path: str
    language: str
    content: str
    summary: str | None = None
    start_line: int
    end_line: int
    token_count: int | None = None
    content_hash: str | None = None
    parent_scope: str | None = None
    node_type: str | None = None
    imports: list[str] = []
    commit_sha: str | None = None


class ChunkContextResponse(BaseModel):
    chunk: ChunkDetail
    context_before: str
    context_after: str
    file_path: str
    total_file_lines: int
    context_start_line: int
    context_end_line: int


class QueryHistoryItem(BaseModel):
    query_id: str
    query: str
    filters: dict | None = None
    strategy: dict | None = None
    result_count: int
    total_latency_ms: int
    created_at: str


class QueryHistoryResponse(BaseModel):
    queries: list[QueryHistoryItem]
    total: int


# ---------------------------------------------------------------------------
# Search endpoint
# ---------------------------------------------------------------------------

@router.get("/search", response_model=SearchResponse)
async def search(
    request: Request,
    q: str = Query(..., min_length=1, max_length=500, description="Search query text"),
    repo: str | None = Query(None, description="Filter by repo"),
    language: str | None = Query(None, description="Filter by language"),
    path_prefix: str | None = Query(None, description="Filter by file path prefix"),
    retriever: str | None = Query(None, description="Override retriever strategy"),
    ranker: str | None = Query(None, description="Override ranker strategy"),
    backend: str | None = Query(None, description="Override index backend"),
    top_k: int = Query(10, ge=1, le=100, description="Number of results"),
):
    retriever_obj = request.app.state.retriever
    ranker_obj = request.app.state.ranker

    cfg = request.app.state.config

    # Resolve retriever + ranker — use overrides or defaults
    try:
        from codesearch.search import RETRIEVER_REGISTRY, RANKER_REGISTRY
    except ImportError:
        raise HTTPException(503, detail={"code": "SEARCH_UNAVAILABLE", "message": "Search module not available"})

    ret_id = retriever or (cfg.retriever.strategy if cfg else None)
    rnk_id = ranker or (cfg.ranker.strategy if cfg else None)

    if not ret_id or ret_id not in RETRIEVER_REGISTRY:
        raise HTTPException(400, detail={"code": "VALIDATION_ERROR", "message": f"Unknown retriever: {ret_id}"})
    if not rnk_id or rnk_id not in RANKER_REGISTRY:
        raise HTTPException(400, detail={"code": "VALIDATION_ERROR", "message": f"Unknown ranker: {rnk_id}"})

    retriever_obj = request.app.state.retriever
    ranker_obj = request.app.state.ranker

    # Create fresh instances if strategy overrides differ from defaults
    if retriever and cfg:
        try:
            retriever_obj = RETRIEVER_REGISTRY[ret_id](
                db_path=cfg.index.db_path, strategy_id=ret_id,
            )
        except Exception as exc:
            raise HTTPException(400, detail={"code": "VALIDATION_ERROR", "message": f"Invalid retriever: {exc}"})
    if ranker and cfg:
        try:
            ranker_obj = RANKER_REGISTRY[rnk_id]()
        except Exception as exc:
            raise HTTPException(400, detail={"code": "VALIDATION_ERROR", "message": f"Invalid ranker: {exc}"})

    if retriever_obj is None or ranker_obj is None:
        raise HTTPException(503, detail={"code": "SEARCH_UNAVAILABLE", "message": "Search pipeline not initialized"})

    retriever_strategy = ret_id
    ranker_strategy = rnk_id

    # Embed query for vector search
    query_vector = None
    t_start = time.perf_counter()
    try:
        from codesearch.embedders import EMBEDDER_REGISTRY
        if cfg:
            embedder_cls = EMBEDDER_REGISTRY.get(cfg.embedder.model_id)
            if embedder_cls:
                embedder = embedder_cls(cfg.embedder)
                query_vector = embedder.embed_single(q, f"query:{q}")
    except Exception:
        pass

    t0 = time.perf_counter()
    candidates = retriever_obj.retrieve(
        q, query_vector, top_k=top_k * 3,
        repo_id=repo, language=language,
    )
    retrieve_ms = int((time.perf_counter() - t0) * 1000)

    t0 = time.perf_counter()
    ranked = ranker_obj.rank(q, candidates, top_k=top_k)
    rerank_ms = int((time.perf_counter() - t0) * 1000)

    total_ms = int((time.perf_counter() - t_start) * 1000)

    results = _to_search_results(ranked)

    query_id = str(uuid.uuid4())

    # Save to query history
    db = request.app.state.db
    if db is not None:
        try:
            saved_id = db.save_query(
                query_text=q,
                filters_json={"repo": repo, "language": language, "path_prefix": path_prefix} if any([repo, language, path_prefix]) else None,
                strategy_json={"retriever": retriever_strategy, "ranker": ranker_strategy},
                top_k=top_k,
                result_count=len(results),
                results_json=[r.model_dump() for r in results],
                latency_ms=total_ms,
                latency_breakdown_json={
                    "retrieve_ms": retrieve_ms,
                    "rerank_ms": rerank_ms,
                    "total_ms": total_ms,
                },
            )
            query_id = saved_id
        except Exception:
            pass  # Don't fail the search if history save fails

    return SearchResponse(
        query_id=query_id,
        query=q,
        results=results,
        metadata=SearchMetadata(
            total_results=len(results),
            retriever_strategy=retriever_strategy,
            ranker_strategy=ranker_strategy,
            backend=backend or "",
            latency=LatencyBreakdown(
                retrieve_ms=retrieve_ms,
                rerank_ms=rerank_ms,
                total_ms=total_ms,
            ),
        ),
    )


# ---------------------------------------------------------------------------
# Search compare (A/B)
# ---------------------------------------------------------------------------

@router.get("/search/compare", response_model=CompareResponse)
async def search_compare(
    request: Request,
    q: str = Query(..., min_length=1, max_length=500),
    repo: str | None = Query(None),
    language: str | None = Query(None),
    path_prefix: str | None = Query(None),
    top_k: int = Query(10, ge=1, le=100),
    retriever_a: str = Query(..., description="Retriever strategy for A"),
    ranker_a: str | None = Query(None),
    backend_a: str | None = Query(None),
    retriever_b: str = Query(..., description="Retriever strategy for B"),
    ranker_b: str | None = Query(None),
    backend_b: str | None = Query(None),
):
    cfg = request.app.state.config
    if not cfg:
        raise HTTPException(503, detail={"code": "SEARCH_UNAVAILABLE", "message": "Config not loaded"})

    try:
        from codesearch.search import RETRIEVER_REGISTRY, RANKER_REGISTRY
    except ImportError:
        raise HTTPException(503, detail={"code": "SEARCH_UNAVAILABLE", "message": "Search module unavailable"})

    # Embed query once for both configs
    query_vector = None
    try:
        from codesearch.embedders import EMBEDDER_REGISTRY
        embedder_cls = EMBEDDER_REGISTRY.get(cfg.embedder.model_id)
        if embedder_cls:
            embedder = embedder_cls(cfg.embedder)
            query_vector = embedder.embed_single(q, f"query:{q}")
    except Exception:
        pass

    def _run_config(ret_strategy: str, rank_strategy: str | None):
        ret = RETRIEVER_REGISTRY[ret_strategy](
            db_path=cfg.index.db_path, strategy_id=ret_strategy,
        )
        rnk = RANKER_REGISTRY[rank_strategy or cfg.ranker.strategy]()
        t0 = time.perf_counter()
        cands = ret.retrieve(q, query_vector, top_k=top_k * 3, repo_id=repo, language=language)
        ranked = rnk.rank(q, cands, top_k=top_k)
        ms = int((time.perf_counter() - t0) * 1000)
        results = _to_search_results(ranked)
        return {
            "results": [r.model_dump() for r in results],
            "metadata": {
                "total_results": len(results),
                "retriever_strategy": ret_strategy,
                "ranker_strategy": rank_strategy or cfg.ranker.strategy,
                "latency": {"total_ms": ms},
            },
        }

    config_a = _run_config(retriever_a, ranker_a)
    config_b = _run_config(retriever_b, ranker_b)

    # Compute overlap
    ids_a = {r["chunk_id"] for r in config_a["results"]}
    ids_b = {r["chunk_id"] for r in config_b["results"]}
    shared = ids_a & ids_b
    union = ids_a | ids_b
    jaccard = len(shared) / len(union) if union else 0.0

    return CompareResponse(
        query_id=str(uuid.uuid4()),
        query=q,
        config_a=config_a,
        config_b=config_b,
        overlap={
            "shared_chunk_ids": sorted(shared),
            "jaccard_similarity": round(jaccard, 3),
        },
    )


# ---------------------------------------------------------------------------
# Chunk endpoints
# ---------------------------------------------------------------------------

@router.get("/chunk/{chunk_id}", response_model=ChunkDetail)
async def get_chunk(request: Request, chunk_id: str):
    chunk = _lookup_chunk(request, chunk_id)
    if chunk is None:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Chunk {chunk_id} not found"})
    return chunk


@router.get("/chunk/{chunk_id}/context", response_model=ChunkContextResponse)
async def get_chunk_context(
    request: Request,
    chunk_id: str,
    context_lines: int = Query(10, ge=0, le=100),
):
    chunk = _lookup_chunk(request, chunk_id)
    if chunk is None:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Chunk {chunk_id} not found"})

    # Read the source file for context
    context_before = ""
    context_after = ""
    total_lines = 0
    context_start = max(1, chunk.start_line - context_lines)
    context_end = chunk.end_line + context_lines

    try:
        cfg = request.app.state.config
        repos_dir = getattr(cfg, "repos_dir", "./data/repos") if cfg else "./data/repos"
        import os
        file_path = os.path.join(repos_dir, chunk.repo_id, chunk.file_path)
        if os.path.exists(file_path):
            with open(file_path) as f:
                all_lines = f.readlines()
            total_lines = len(all_lines)
            context_end = min(context_end, total_lines)

            before_lines = all_lines[context_start - 1 : chunk.start_line - 1]
            after_lines = all_lines[chunk.end_line : context_end]
            context_before = "".join(before_lines)
            context_after = "".join(after_lines)
    except Exception:
        pass

    return ChunkContextResponse(
        chunk=chunk,
        context_before=context_before,
        context_after=context_after,
        file_path=chunk.file_path,
        total_file_lines=total_lines,
        context_start_line=context_start,
        context_end_line=context_end,
    )


# ---------------------------------------------------------------------------
# Feedback endpoint
# ---------------------------------------------------------------------------

@router.post("/feedback", response_model=FeedbackResponse, status_code=201)
async def submit_feedback(request: Request, body: FeedbackRequest):
    db = request.app.state.db
    if db is None:
        raise HTTPException(500, detail={"code": "DATABASE_ERROR", "message": "No database configured"})

    # Validate query_id exists
    query = db.get_query(body.query_id)
    if query is None:
        raise HTTPException(400, detail={
            "code": "VALIDATION_ERROR",
            "message": f"query_id {body.query_id} not found in query history",
        })

    judgment_id = db.create_judgment(
        query_id=body.query_id,
        query_text=query["query_text"],
        chunk_id=body.chunk_id,
        relevance_score=body.relevance,
        judged_by=body.judged_by,
    )

    return FeedbackResponse(judgment_id=judgment_id)


# ---------------------------------------------------------------------------
# Query history
# ---------------------------------------------------------------------------

@router.get("/query-history", response_model=QueryHistoryResponse)
async def query_history(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    db = request.app.state.db
    if db is None:
        raise HTTPException(500, detail={"code": "DATABASE_ERROR", "message": "No database configured"})

    rows, total = db.list_queries(limit=limit, offset=offset)
    queries = [
        QueryHistoryItem(
            query_id=str(r["query_id"]),
            query=r["query_text"],
            filters=r.get("filters_json"),
            strategy=r.get("strategy_json"),
            result_count=r["result_count"],
            total_latency_ms=r["latency_ms"],
            created_at=str(r["created_at"]),
        )
        for r in rows
    ]
    return QueryHistoryResponse(queries=queries, total=total)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _to_search_results(ranked: list) -> list[SearchResult]:
    """Convert retriever/ranker output (ScoredChunk) to SearchResult models."""
    results = []
    for item in ranked:
        # ScoredChunk has a .chunk (Chunk dataclass) + score fields
        if hasattr(item, "chunk"):
            c = item.chunk
            d = c.__dict__ if hasattr(c, "__dict__") else {}
            results.append(SearchResult(
                chunk_id=d.get("chunk_id", ""),
                repo_id=d.get("repo_id", ""),
                file_path=d.get("file_path", ""),
                language=d.get("language", ""),
                content=d.get("content", ""),
                summary=d.get("summary"),
                start_line=d.get("start_line", 0),
                end_line=d.get("end_line", 0),
                parent_scope=getattr(d.get("metadata"), "parent_scope", None) if d.get("metadata") else None,
                node_type=getattr(d.get("metadata"), "node_type", None) if d.get("metadata") else None,
                scores={
                    "retrieval_score": item.retrieval_score,
                    "rerank_score": item.rerank_score if item.rerank_score is not None else 0.0,
                    "final_score": item.score,
                },
                retrieval_source=item.source,
                reranker_used="cross_encoder" if item.rerank_score is not None else "none",
            ))
        else:
            # Fallback for dict-like objects
            if hasattr(item, "model_dump"):
                d = item.model_dump()
            elif hasattr(item, "__dict__"):
                d = {k: v for k, v in item.__dict__.items() if not k.startswith("_")}
            else:
                d = dict(item)
            results.append(SearchResult(
                chunk_id=d.get("chunk_id", ""),
                repo_id=d.get("repo_id", ""),
                file_path=d.get("file_path", ""),
                language=d.get("language", ""),
                content=d.get("content", ""),
                summary=d.get("summary"),
                start_line=d.get("start_line", 0),
                end_line=d.get("end_line", 0),
                parent_scope=d.get("parent_scope"),
                node_type=d.get("node_type"),
                scores=d.get("scores", {}),
                retrieval_source=d.get("retrieval_source", ""),
                reranker_used=d.get("reranker_used", ""),
            ))
    return results


def _lookup_chunk(request: Request, chunk_id: str) -> ChunkDetail | None:
    """Look up a chunk by ID from the index backend."""
    # Try SQLite local DB first
    db = request.app.state.db
    if db is None:
        return None

    try:
        # Check if the DB has a get_chunk method (SQLite backend)
        if hasattr(db, "get_chunk"):
            row = db.get_chunk(chunk_id)
            if row:
                return ChunkDetail(**row)
    except Exception:
        pass

    # Try via retriever backend
    retriever = request.app.state.retriever
    if retriever and hasattr(retriever, "get_chunk"):
        try:
            chunk = retriever.get_chunk(chunk_id)
            if chunk:
                d = chunk.model_dump() if hasattr(chunk, "model_dump") else dict(chunk)
                return ChunkDetail(**d)
        except Exception:
            pass

    return None
