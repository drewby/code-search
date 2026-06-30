"""Pipeline trigger and SSE streaming routes."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
import uuid
from collections import deque
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

logger = logging.getLogger(__name__)
router = APIRouter()

# ---------------------------------------------------------------------------
# In-memory pipeline run state (single-process MVP)
# ---------------------------------------------------------------------------

_current_run_lock = threading.Lock()
_current_run_id: str | None = None
_event_queues: dict[str, deque] = {}  # run_id -> event buffer


class PipelineRunRequest(BaseModel):
    config_path: str | None = None
    repo: str | None = None
    incremental: bool = True
    chunker_strategy: str | None = None
    max_chunk_tokens: int | None = None
    min_chunk_tokens: int | None = None
    overlap_tokens: int | None = None
    enrichment_enabled: bool | None = None


class PipelineRunSummary(BaseModel):
    run_id: str
    repo_id: str
    status: str
    started_at: str
    completed_at: str | None = None
    files_processed: int = 0
    chunks_created: int = 0
    embeddings_computed: int = 0
    embeddings_cached: int = 0
    cost_estimate: float = 0.0
    error_message: str | None = None


class PipelineRunsResponse(BaseModel):
    runs: list[PipelineRunSummary]
    total: int


class StrategyInfo(BaseModel):
    strategy_id: str
    name: str
    description: str = ""
    config_schema: dict | None = None


class StrategiesResponse(BaseModel):
    stages: dict[str, list[StrategyInfo]]


# ---------------------------------------------------------------------------
# SSE event sink — bridges the pipeline EventSink protocol to HTTP SSE
# ---------------------------------------------------------------------------

class SSEEventSink:
    """EventSink implementation that buffers events for SSE streaming."""

    def __init__(self, run_id: str):
        self.run_id = run_id
        self._events: deque = deque(maxlen=10000)
        self._done = threading.Event()
        _event_queues[run_id] = self._events

    def emit(self, event: Any) -> None:
        event_type = type(event).__name__ if not isinstance(event, dict) else event.get("type", "event")
        data = event if isinstance(event, dict) else (
            event.__dict__ if hasattr(event, "__dict__") else {"message": str(event)}
        )
        self._events.append({
            "event": _camel_to_snake(event_type),
            "data": data,
            "timestamp": time.time(),
        })

    def complete(self) -> None:
        self._done.set()

    @property
    def done(self) -> bool:
        return self._done.is_set()

    def cleanup(self) -> None:
        _event_queues.pop(self.run_id, None)


def _camel_to_snake(name: str) -> str:
    import re
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


# ---------------------------------------------------------------------------
# POST /api/pipeline/run — trigger pipeline, stream SSE
# ---------------------------------------------------------------------------

@router.post("/run")
async def run_pipeline(request: Request, body: PipelineRunRequest):
    global _current_run_id

    with _current_run_lock:
        if _current_run_id is not None:
            raise HTTPException(
                409,
                detail={
                    "code": "PIPELINE_BUSY",
                    "message": f"Pipeline run {_current_run_id} already in progress",
                },
            )
        run_id = str(uuid.uuid4())
        _current_run_id = run_id

    sink = SSEEventSink(run_id)

    # Start pipeline in background thread
    cfg_path = body.config_path or request.app.state.config_path
    thread = threading.Thread(
        target=_run_pipeline_thread,
        args=(run_id, cfg_path, body.repo, body.incremental, sink, request.app.state.db, body),
        daemon=True,
    )
    thread.start()

    # Return SSE stream
    return StreamingResponse(
        _sse_generator(run_id, sink),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Run-Id": run_id,
        },
    )


def _run_pipeline_thread(
    run_id: str,
    config_path: str,
    repo: str | None,
    incremental: bool,
    sink: SSEEventSink,
    db: Any,
    body: PipelineRunRequest | None = None,
) -> None:
    """Execute the pipeline in a background thread."""
    global _current_run_id
    try:
        from codesearch.config import load_config
        cfg = load_config(config_path)

        # Apply config overrides from request
        if body:
            if body.chunker_strategy and hasattr(cfg, "chunker"):
                cfg.chunker.strategy = body.chunker_strategy
            if body.max_chunk_tokens is not None and hasattr(cfg, "chunker"):
                cfg.chunker.max_chunk_tokens = body.max_chunk_tokens
            if body.min_chunk_tokens is not None and hasattr(cfg, "chunker"):
                cfg.chunker.min_chunk_tokens = body.min_chunk_tokens
            if body.overlap_tokens is not None and hasattr(cfg, "chunker"):
                cfg.chunker.overlap_tokens = body.overlap_tokens
            if body.enrichment_enabled is not None and hasattr(cfg, "enrichments"):
                if not body.enrichment_enabled:
                    cfg.enrichments = []

        from codesearch.pipeline import run_pipeline
        run_pipeline(cfg, incremental=incremental, event_sink=sink, metadata_db=db)

    except ImportError as exc:
        sink.emit({"type": "pipeline_error", "error": f"Module not available: {exc}"})
    except Exception as exc:
        logger.exception("Pipeline run %s failed", run_id)
        sink.emit({"type": "pipeline_error", "error": str(exc)})
    finally:
        sink.complete()
        with _current_run_lock:
            _current_run_id = None


async def _sse_generator(run_id: str, sink: SSEEventSink):
    """Async generator that yields SSE events."""
    sent = 0
    try:
        while True:
            events = sink._events
            while sent < len(events):
                ev = events[sent]
                sent += 1
                yield f"event: {ev['event']}\ndata: {json.dumps(ev['data'], default=str)}\n\n"

            if sink.done and sent >= len(events):
                yield f"event: done\ndata: {json.dumps({'run_id': run_id})}\n\n"
                break

            await asyncio.sleep(0.2)
    finally:
        sink.cleanup()


# ---------------------------------------------------------------------------
# GET /api/pipeline/strategies — list available strategies
# ---------------------------------------------------------------------------

@router.get("/strategies", response_model=StrategiesResponse)
async def list_strategies(request: Request):
    stages: dict[str, list[StrategyInfo]] = {}

    # Try to read from registry modules
    registries = {
        "chunker": "codesearch.chunker",
        "enricher": "codesearch.enricher",
        "embedder": "codesearch.embedder",
        "retriever": "codesearch.search",
        "ranker": "codesearch.search",
        "index_writer": "codesearch.index_writer",
    }

    for stage, module_name in registries.items():
        stage_strategies = []
        try:
            import importlib
            mod = importlib.import_module(module_name)
            registry_name = f"{stage.upper()}_REGISTRY"
            registry = getattr(mod, registry_name, None)
            if registry and isinstance(registry, dict):
                for sid, cls in registry.items():
                    info = StrategyInfo(
                        strategy_id=sid,
                        name=getattr(cls, "name", sid),
                        description=getattr(cls, "description", ""),
                        config_schema=(
                            cls.config_schema()
                            if hasattr(cls, "config_schema")
                            else None
                        ),
                    )
                    stage_strategies.append(info)
        except (ImportError, Exception):
            pass

        stages[stage] = stage_strategies

    return StrategiesResponse(stages=stages)


# ---------------------------------------------------------------------------
# GET /api/pipeline/runs — list previous runs
# ---------------------------------------------------------------------------

@router.get("/runs", response_model=PipelineRunsResponse)
async def list_pipeline_runs(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    repo: str | None = Query(None),
):
    db = request.app.state.db
    if db is None:
        return PipelineRunsResponse(runs=[], total=0)

    rows, total = db.list_indexing_runs(repo_id=repo, limit=limit, offset=offset)
    runs = [
        PipelineRunSummary(
            run_id=str(r["run_id"]),
            repo_id=r.get("repo_id", ""),
            status=r.get("status", "unknown"),
            started_at=str(r.get("started_at", "")),
            completed_at=str(r["completed_at"]) if r.get("completed_at") else None,
            files_processed=r.get("files_processed", 0),
            chunks_created=r.get("chunks_created", 0),
            embeddings_computed=r.get("embeddings_computed", 0),
            embeddings_cached=r.get("embeddings_cached", 0),
            cost_estimate=float(r.get("cost_estimate", 0)),
            error_message=r.get("error_message"),
        )
        for r in rows
    ]
    return PipelineRunsResponse(runs=runs, total=total)
