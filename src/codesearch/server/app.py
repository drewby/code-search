"""FastAPI application factory for the codesearch server."""

from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from codesearch.server.routes import router as search_router
from codesearch.server.pipeline_routes import router as pipeline_router
from codesearch.server.eval_routes import router as eval_router

# ---------------------------------------------------------------------------
# Application state — populated during lifespan
# ---------------------------------------------------------------------------

_start_time: float = 0.0


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown lifecycle for the FastAPI app."""
    global _start_time
    _start_time = time.time()

    config_path = os.environ.get("CODESEARCH_CONFIG", "codesearch.yaml")

    # Load config
    try:
        from codesearch.config import load_config
        cfg = load_config(config_path)
    except ImportError:
        cfg = None
    except Exception:
        cfg = None

    app.state.config = cfg
    app.state.config_path = config_path

    # Initialize database
    db = _init_db(cfg)
    app.state.db = db

    # Initialize retriever/ranker (lazy — may not be available yet)
    app.state.retriever = None
    app.state.ranker = None
    if cfg:
        try:
            from codesearch.search import RETRIEVER_REGISTRY, RANKER_REGISTRY
            ret_id = cfg.retriever.strategy
            rnk_id = cfg.ranker.strategy
            if ret_id in RETRIEVER_REGISTRY:
                app.state.retriever = RETRIEVER_REGISTRY[ret_id](
                    db_path=cfg.index.db_path, strategy_id=ret_id,
                )
            if rnk_id in RANKER_REGISTRY:
                app.state.ranker = RANKER_REGISTRY[rnk_id]()
        except (ImportError, AttributeError):
            pass

    yield

    # Shutdown
    if db is not None:
        db.close()


def create_app() -> FastAPI:
    """FastAPI app factory."""
    app = FastAPI(
        title="CodeSearch API",
        version="0.1.0",
        description="Code search experimentation platform",
        lifespan=lifespan,
    )

    # CORS — allow all origins for MVP (internal tool, no auth)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Mount routers
    app.include_router(search_router, prefix="/api")
    app.include_router(pipeline_router, prefix="/api/pipeline")
    app.include_router(eval_router, prefix="/api/eval")

    # Top-level health endpoint
    @app.get("/api/health")
    async def health():
        return {
            "status": "ok",
            "version": "0.1.0",
            "uptime_seconds": round(time.time() - _start_time, 1),
        }

    @app.get("/api/stats")
    async def stats():
        db = app.state.db
        if db is None:
            return {"error": {"code": "DATABASE_ERROR", "message": "No database configured"}}
        return db.get_stats()

    return app


def _init_db(cfg: Any):
    """Create a MetadataStore from config."""
    db_url = None
    if cfg:
        db_url = getattr(cfg, "database_url", None) or getattr(cfg, "db_url", None)

    if db_url and str(db_url).startswith("postgres"):
        from codesearch.db import PostgresMetadataStore
        store = PostgresMetadataStore(db_url, use_pool=True)
        store.initialize()
        return store

    # Fall back to SQLite
    try:
        from codesearch.local_db import SQLiteMetadataStore
        db_path = "./data/codesearch.db"
        if cfg:
            db_path = getattr(cfg, "metadata_db", None) or db_path
        store = SQLiteMetadataStore(db_path)
        store.initialize()
        return store
    except ImportError:
        return None
