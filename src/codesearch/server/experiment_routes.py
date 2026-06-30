"""Experiment tracking routes — hypothesis, changes, outcomes, metric trends."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

router = APIRouter()


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class ExperimentCreate(BaseModel):
    name: str
    hypothesis: str
    changes: str
    config: dict = {}
    baseline_run_id: str | None = None


class ExperimentResult(BaseModel):
    experiment_id: str
    name: str
    hypothesis: str
    changes: str
    config: dict
    baseline_run_id: str | None = None
    eval_run_id: str | None = None
    status: str
    outcome: str | None = None
    metrics: dict | None = None
    baseline_metrics: dict | None = None
    created_at: str
    completed_at: str | None = None


class ExperimentListResponse(BaseModel):
    experiments: list[ExperimentResult]
    total: int


# ---------------------------------------------------------------------------
# GET /api/experiments — list all experiments
# ---------------------------------------------------------------------------

@router.get("", response_model=ExperimentListResponse)
async def list_experiments(
    request: Request,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    db = request.app.state.db
    if db is None:
        return ExperimentListResponse(experiments=[], total=0)

    rows, total = db.list_experiments(limit=limit, offset=offset)
    experiments = [_format_experiment(r) for r in rows]
    return ExperimentListResponse(experiments=experiments, total=total)


# ---------------------------------------------------------------------------
# POST /api/experiments — create an experiment record
# ---------------------------------------------------------------------------

@router.post("", response_model=ExperimentResult)
async def create_experiment(request: Request, body: ExperimentCreate):
    db = request.app.state.db
    if db is None:
        raise HTTPException(500, detail="No database configured")

    eid = db.create_experiment(
        name=body.name,
        hypothesis=body.hypothesis,
        changes=body.changes,
        config=body.config,
        baseline_run_id=body.baseline_run_id,
    )
    row = db.get_experiment(eid)
    return _format_experiment(row)


# ---------------------------------------------------------------------------
# GET /api/experiments/{id} — get single experiment
# ---------------------------------------------------------------------------

@router.get("/{experiment_id}", response_model=ExperimentResult)
async def get_experiment(request: Request, experiment_id: str):
    db = request.app.state.db
    if db is None:
        raise HTTPException(500, detail="No database configured")

    row = db.get_experiment(experiment_id)
    if row is None:
        raise HTTPException(404, detail="Experiment not found")
    return _format_experiment(row)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _format_experiment(row: dict[str, Any]) -> ExperimentResult:
    config = row.get("config_json", "{}")
    if isinstance(config, str):
        config = json.loads(config) if config else {}

    metrics = row.get("metrics_json")
    if isinstance(metrics, str):
        metrics = json.loads(metrics) if metrics else None

    baseline_metrics = row.get("baseline_metrics_json")
    if isinstance(baseline_metrics, str):
        baseline_metrics = json.loads(baseline_metrics) if baseline_metrics else None

    return ExperimentResult(
        experiment_id=row["experiment_id"],
        name=row["name"],
        hypothesis=row["hypothesis"],
        changes=row["changes"],
        config=config,
        baseline_run_id=row.get("baseline_run_id"),
        eval_run_id=row.get("eval_run_id"),
        status=row["status"],
        outcome=row.get("outcome"),
        metrics=metrics,
        baseline_metrics=baseline_metrics,
        created_at=row["created_at"],
        completed_at=row.get("completed_at"),
    )
