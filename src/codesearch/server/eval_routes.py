"""Eval run trigger and results listing routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

router = APIRouter()


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class EvalMetrics(BaseModel):
    mrr: float | None = None
    ndcg_at_5: float | None = None
    ndcg_at_10: float | None = None
    recall_at_10: float | None = None
    recall_at_100: float | None = None
    precision_at_10: float | None = None
    latency_p50_ms: int | None = None
    latency_p95_ms: int | None = None
    latency_p99_ms: int | None = None


class EvalComparison(BaseModel):
    baseline_run_id: str
    mrr_delta: float | None = None
    ndcg_at_10_delta: float | None = None


class EvalRunResult(BaseModel):
    run_id: str
    status: str
    config_snapshot: dict = {}
    dataset_version: str = ""
    metrics: EvalMetrics = EvalMetrics()
    per_query_type: dict | None = None
    comparison: EvalComparison | None = None
    created_at: str


class EvalResultsListResponse(BaseModel):
    results: list[EvalRunResult]
    total: int


# ---------------------------------------------------------------------------
# GET /api/eval/run — trigger eval (synchronous)
# ---------------------------------------------------------------------------

@router.get("/run")
async def run_eval(
    request: Request,
    dataset_path: str | None = Query(None, description="Path to eval dataset JSON"),
    compare_to: str | None = Query(None, description="Previous run_id for delta comparison"),
    retriever: str | None = Query(None, description="Retriever strategy override"),
    ranker: str | None = Query(None, description="Ranker strategy override"),
    top_k: int | None = Query(None, ge=1, le=100, description="Top-K results to evaluate"),
):
    db = request.app.state.db
    cfg = request.app.state.config

    if db is None:
        raise HTTPException(500, detail={"code": "DATABASE_ERROR", "message": "No database configured"})

    # Import eval harness
    try:
        from codesearch.eval import EvalHarness
    except ImportError:
        raise HTTPException(
            503,
            detail={"code": "PIPELINE_ERROR", "message": "Eval module not available (codesearch.eval)"},
        )

    run_id = db.create_eval_run(
        config_snapshot={
            **(cfg.model_dump() if cfg and hasattr(cfg, "model_dump") else {}),
            **({"retriever_override": retriever} if retriever else {}),
            **({"ranker_override": ranker} if ranker else {}),
            **({"top_k_override": top_k} if top_k else {}),
        },
        dataset_version="v1",
        dataset_path=dataset_path,
    )

    try:
        harness = EvalHarness(cfg)
        results = harness.run(
            dataset_path=dataset_path,
            compare_to=compare_to,
            retriever_override=retriever,
            ranker_override=ranker,
            top_k_override=top_k,
        )

        metrics = results.get("metrics", {})
        comparison = results.get("comparison")

        db.complete_eval_run(
            run_id,
            status="completed",
            metrics_json=metrics,
            per_query_json=results.get("per_query_type"),
            comparison_run_id=compare_to,
            comparison_json=comparison,
        )

        return _format_eval_result(db.get_eval_run(run_id))

    except Exception as exc:
        db.complete_eval_run(run_id, status="failed", metrics_json={"error": str(exc)})
        raise HTTPException(
            500,
            detail={"code": "PIPELINE_ERROR", "message": f"Eval run failed: {exc}"},
        )


# ---------------------------------------------------------------------------
# GET /api/eval/results — list eval results
# ---------------------------------------------------------------------------

@router.get("/results", response_model=EvalResultsListResponse)
async def list_eval_results(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    db = request.app.state.db
    if db is None:
        return EvalResultsListResponse(results=[], total=0)

    rows, total = db.list_eval_runs(limit=limit, offset=offset)
    results = [_format_eval_result(r) for r in rows]
    return EvalResultsListResponse(results=results, total=total)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _format_eval_result(row: dict[str, Any] | None) -> EvalRunResult:
    if row is None:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "Eval run not found"})

    metrics_raw = row.get("metrics_json", {})
    if isinstance(metrics_raw, str):
        import json
        metrics_raw = json.loads(metrics_raw)

    comparison_raw = row.get("comparison_json")
    comparison = None
    if comparison_raw and row.get("comparison_run_id"):
        if isinstance(comparison_raw, str):
            import json
            comparison_raw = json.loads(comparison_raw)
        comparison = EvalComparison(
            baseline_run_id=str(row["comparison_run_id"]),
            mrr_delta=comparison_raw.get("mrr_delta"),
            ndcg_at_10_delta=comparison_raw.get("ndcg_at_10_delta"),
        )

    per_query_raw = row.get("per_query_json")
    if isinstance(per_query_raw, str):
        import json
        per_query_raw = json.loads(per_query_raw)

    return EvalRunResult(
        run_id=str(row["run_id"]),
        status=row.get("status", "unknown"),
        config_snapshot=row.get("config_snapshot", {}),
        dataset_version=row.get("dataset_version", ""),
        metrics=EvalMetrics(
            mrr=metrics_raw.get("mrr"),
            ndcg_at_5=metrics_raw.get("ndcg_at_5"),
            ndcg_at_10=metrics_raw.get("ndcg_at_10"),
            recall_at_10=metrics_raw.get("recall_at_10"),
            recall_at_100=metrics_raw.get("recall_at_100"),
            precision_at_10=metrics_raw.get("precision_at_10"),
            latency_p50_ms=metrics_raw.get("latency_p50_ms"),
            latency_p95_ms=metrics_raw.get("latency_p95_ms"),
            latency_p99_ms=metrics_raw.get("latency_p99_ms"),
        ),
        per_query_type=per_query_raw,
        comparison=comparison,
        created_at=str(row.get("created_at", "")),
    )
