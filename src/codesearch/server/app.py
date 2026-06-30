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
from codesearch.server.data_routes import router as data_router
from codesearch.server.experiment_routes import router as experiment_router
from codesearch.server.config_routes import router as config_router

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
    app.include_router(experiment_router, prefix="/api/experiments")
    app.include_router(data_router, prefix="/api")
    app.include_router(config_router, prefix="/api/config")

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
        result = db.get_stats()

        # Augment with index DB stats (chunks live in a separate DB)
        _cfg = app.state.config
        if _cfg and hasattr(_cfg, "index") and hasattr(_cfg.index, "db_path"):
            try:
                import sqlite3
                idx_conn = sqlite3.connect(_cfg.index.db_path)
                result["repos"] = idx_conn.execute(
                    "SELECT COUNT(DISTINCT repo_id) FROM chunks"
                ).fetchone()[0]
                result["chunk_cache"] = idx_conn.execute(
                    "SELECT COUNT(*) FROM chunks"
                ).fetchone()[0]
                result["enrichment_cache"] = idx_conn.execute(
                    "SELECT COUNT(*) FROM chunk_enrichments"
                ).fetchone()[0]
                idx_conn.close()
            except Exception:
                pass
        return result

    # --- Serve frontend SPA (production mode) ---
    _mount_frontend(app)

    return app


def _mount_frontend(app: FastAPI) -> None:
    """Mount the built React frontend as static files with SPA catch-all."""
    import os
    from pathlib import Path

    # Look for frontend dist relative to project root
    frontend_dist = os.environ.get("FRONTEND_DIST", None)
    if frontend_dist is None:
        # Try common locations
        candidates = [
            Path(__file__).resolve().parents[3] / "frontend" / "dist",
            Path.cwd() / "frontend" / "dist",
        ]
        for c in candidates:
            if c.exists() and (c / "index.html").exists():
                frontend_dist = str(c)
                break

    if frontend_dist and Path(frontend_dist).exists():
        from fastapi.staticfiles import StaticFiles
        from fastapi.responses import FileResponse

        # Mount static assets (JS, CSS, images)
        assets_dir = Path(frontend_dist) / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        # SPA catch-all: serve index.html for all non-API routes
        @app.get("/{path:path}")
        async def spa_catch_all(path: str):
            # Don't intercept /api routes
            if path.startswith("api"):
                from fastapi import HTTPException
                raise HTTPException(404)
            file_path = Path(frontend_dist) / path
            if file_path.exists() and file_path.is_file():
                return FileResponse(str(file_path))
            return FileResponse(str(Path(frontend_dist) / "index.html"))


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


# Module-level app instance for uvicorn (e.g., `uvicorn codesearch.server.app:app`)
app = create_app()
