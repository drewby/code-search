"""Config API routes — exposes pipeline configuration and allows repo management."""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Any

import yaml
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter()


# ---------------------------------------------------------------------------
# Response / request models
# ---------------------------------------------------------------------------

class RepoInfo(BaseModel):
    repo_id: str
    url: str
    branch: str


class AddRepoRequest(BaseModel):
    repo_id: str | None = None
    url: str
    branch: str = "main"


class RemoveRepoRequest(BaseModel):
    repo_id: str


class ConfigResponse(BaseModel):
    repos: list[RepoInfo]
    sync: dict[str, Any]
    tokenizer: dict[str, Any]
    chunker: dict[str, Any]
    enrichments: list[dict[str, Any]]
    embedder: dict[str, Any]
    index: dict[str, Any]
    retriever: dict[str, Any]
    ranker: dict[str, Any]
    metadata_db: str


# ---------------------------------------------------------------------------
# GET /api/config — return current pipeline configuration
# ---------------------------------------------------------------------------

@router.get("", response_model=ConfigResponse)
async def get_config(request: Request):
    cfg = request.app.state.config
    if cfg is None:
        raise HTTPException(
            503,
            detail="No config loaded. Set CODESEARCH_CONFIG env var and restart the server.",
        )

    return ConfigResponse(
        repos=[RepoInfo(repo_id=r.repo_id, url=r.url, branch=r.branch) for r in cfg.repos],
        sync={
            "repos_dir": cfg.sync.repos_dir,
            "max_file_size_bytes": cfg.sync.max_file_size_bytes,
            "exclude_patterns": cfg.sync.exclude_patterns,
        },
        tokenizer={"strategy": cfg.tokenizer.strategy, **cfg.tokenizer.params},
        chunker={
            "strategy": cfg.chunker.strategy,
            "max_chunk_tokens": cfg.chunker.max_chunk_tokens,
            "min_chunk_tokens": cfg.chunker.min_chunk_tokens,
            "overlap_tokens": cfg.chunker.overlap_tokens,
        },
        enrichments=[
            {
                "type": e.enrichment_type,
                "field_name": e.field_name,
                "language": e.language,
                "enabled": e.enabled,
            }
            for e in cfg.enrichments
        ],
        embedder={
            "model_id": cfg.embedder.model_id,
            "batch_size": cfg.embedder.batch_size,
            "max_retries": cfg.embedder.max_retries,
            "rpm": cfg.embedder.rpm,
            "dimensions": cfg.embedder.dimensions,
        },
        index={
            "target": cfg.index.target,
            "db_path": cfg.index.db_path,
        },
        retriever={"strategy": cfg.retriever.strategy, **cfg.retriever.params},
        ranker={"strategy": cfg.ranker.strategy, **cfg.ranker.params},
        metadata_db=cfg.metadata_db,
    )


# ---------------------------------------------------------------------------
# POST /api/config/repos — add a new repo to the config
# ---------------------------------------------------------------------------

@router.post("/repos", response_model=RepoInfo)
async def add_repo(request: Request, body: AddRepoRequest):
    cfg = request.app.state.config
    if cfg is None:
        raise HTTPException(500, detail="No config loaded")

    # Derive repo_id from URL if not provided
    repo_id = body.repo_id
    if not repo_id:
        # Extract "owner/name" from GitHub URL
        url = body.url.rstrip("/").removesuffix(".git")
        parts = url.split("/")
        if len(parts) >= 2:
            repo_id = f"{parts[-2]}/{parts[-1]}"
        else:
            repo_id = parts[-1]

    # Check for duplicates
    for r in cfg.repos:
        if r.repo_id == repo_id:
            raise HTTPException(409, detail=f"Repo '{repo_id}' already exists")

    # Add to in-memory config
    from codesearch.models import RepoConfig
    new_repo = RepoConfig(repo_id=repo_id, url=body.url, branch=body.branch)
    cfg.repos.append(new_repo)

    # Persist to YAML config file
    config_path = request.app.state.config_path
    _save_config_yaml(config_path, cfg)

    return RepoInfo(repo_id=repo_id, url=body.url, branch=body.branch)


# ---------------------------------------------------------------------------
# DELETE /api/config/repos — remove a repo from the config
# ---------------------------------------------------------------------------

@router.delete("/repos")
async def remove_repo(request: Request, body: RemoveRepoRequest):
    cfg = request.app.state.config
    if cfg is None:
        raise HTTPException(500, detail="No config loaded")

    original_len = len(cfg.repos)
    cfg.repos = [r for r in cfg.repos if r.repo_id != body.repo_id]

    if len(cfg.repos) == original_len:
        raise HTTPException(404, detail=f"Repo '{body.repo_id}' not found")

    # Persist to YAML config file
    config_path = request.app.state.config_path
    _save_config_yaml(config_path, cfg)

    return {"status": "removed", "repo_id": body.repo_id}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _save_config_yaml(config_path: str, cfg) -> None:
    """Write the current config back to disk as YAML."""
    from pathlib import Path

    data: dict[str, Any] = {
        "repos": [
            {"repo_id": r.repo_id, "url": r.url, "branch": r.branch}
            for r in cfg.repos
        ],
        "sync": {
            "repos_dir": cfg.sync.repos_dir,
            "max_file_size_bytes": cfg.sync.max_file_size_bytes,
            "exclude_patterns": cfg.sync.exclude_patterns,
        },
        "tokenizer": {"strategy": cfg.tokenizer.strategy, **cfg.tokenizer.params},
        "chunker": {
            "strategy": cfg.chunker.strategy,
            "max_chunk_tokens": cfg.chunker.max_chunk_tokens,
            "min_chunk_tokens": cfg.chunker.min_chunk_tokens,
            "overlap_tokens": cfg.chunker.overlap_tokens,
        },
        "enrichments": [
            {
                "type": e.enrichment_type,
                "field_name": e.field_name,
                "language": e.language,
                "enabled": e.enabled,
            }
            for e in cfg.enrichments
        ],
        "embedder": {
            "model_id": cfg.embedder.model_id,
            "api_key_env": cfg.embedder.api_key_env,
            **({"api_base": cfg.embedder.api_base} if cfg.embedder.api_base else {}),
            **({"api_base_env": cfg.embedder.api_base_env} if cfg.embedder.api_base_env else {}),
            "batch_size": cfg.embedder.batch_size,
            "max_retries": cfg.embedder.max_retries,
            "rpm": cfg.embedder.rpm,
            **({"dimensions": cfg.embedder.dimensions} if cfg.embedder.dimensions else {}),
        },
        "index": {
            "target": cfg.index.target,
            "db_path": cfg.index.db_path,
        },
        "retriever": {"strategy": cfg.retriever.strategy, **cfg.retriever.params},
        "ranker": {"strategy": cfg.ranker.strategy, **cfg.ranker.params},
        "metadata_db": cfg.metadata_db,
    }

    path = Path(config_path)
    with open(path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)
    logger.info("Config saved to %s", config_path)
