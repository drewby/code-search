"""Evaluation harness — runs retrieval configs against the eval dataset.

Usage (programmatic):
    harness = EvalHarness()
    dataset = harness.load_dataset("eval/dataset.json")
    result  = harness.run_eval(retriever, ranker, dataset)
    harness.print_report(result)

The harness also supports ``--compare`` mode: run two configs and output
a delta table so you can see exactly where one config wins or loses.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from codesearch.eval.metrics import (
    mrr,
    ndcg,
    precision_at_k,
    recall_at_k,
    Result,
)
from codesearch.search.base import RankerStrategy, RetrieverStrategy, ScoredChunk


# ---------------------------------------------------------------------------
# Dataset types
# ---------------------------------------------------------------------------

@dataclass
class ExpectedResult:
    file_path: str
    function_or_class: str
    relevance: int  # 0-3
    notes: str = ""
    verified: bool = False


@dataclass
class EvalQuery:
    query_id: str
    query_text: str
    category: str  # conceptual | navigational | dependency
    target_repos: list[str]
    expected_results: list[ExpectedResult]
    notes: str = ""


@dataclass
class EvalDataset:
    version: str
    created_at: str
    queries: list[EvalQuery]

    @property
    def category_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for q in self.queries:
            counts[q.category] = counts.get(q.category, 0) + 1
        return counts


# ---------------------------------------------------------------------------
# Eval result types
# ---------------------------------------------------------------------------

@dataclass
class QueryEvalResult:
    query_id: str
    query_text: str
    category: str
    target_repos: list[str]
    ranked_results: list[Result]  # (chunk_id, relevance)
    ideal_relevances: list[int]
    first_relevant_rank: int | None  # 1-based, or None
    latency_ms: float = 0.0


@dataclass
class EvalResult:
    run_id: str
    config_snapshot: dict[str, Any]
    dataset_version: str
    timestamp: str
    query_results: list[QueryEvalResult]

    # Aggregate metrics
    mrr_score: float = 0.0
    ndcg_at_5: float = 0.0
    ndcg_at_10: float = 0.0
    recall_at_10: float = 0.0
    recall_at_100: float = 0.0
    precision_at_10: float = 0.0

    # Per-category breakdowns
    metrics_by_category: dict[str, dict[str, float]] = field(default_factory=dict)

    # Per-repo breakdowns
    metrics_by_repo: dict[str, dict[str, float]] = field(default_factory=dict)

    # Per-repo × per-category matrix (keys are "repo_id:category")
    metrics_by_repo_category: dict[str, dict[str, float]] = field(default_factory=dict)

    # Latency summary
    latency_p50_ms: float = 0.0
    latency_p95_ms: float = 0.0
    latency_p99_ms: float = 0.0


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------

class EvalHarness:
    """Runs a retriever + ranker against an eval dataset and computes metrics."""

    def __init__(self, cfg: Any | None = None):
        self.cfg = cfg

    def run(
        self,
        dataset_path: str | None = None,
        compare_to: str | None = None,
        retriever_override: str | None = None,
        ranker_override: str | None = None,
        top_k_override: int | None = None,
        metadata_db=None,
    ) -> dict[str, Any]:
        """High-level convenience: load dataset, build retriever/ranker from config, run eval.

        Returns a dict with 'metrics', 'per_query_type', 'result' keys.
        """
        from codesearch.search import RETRIEVER_REGISTRY, RANKER_REGISTRY

        cfg = self.cfg
        # Resolve dataset path
        ds_path = dataset_path or "eval/dataset.json"
        if cfg and hasattr(cfg, "eval"):
            eval_cfg = cfg.eval if not isinstance(cfg.eval, dict) else type("X", (), cfg.eval)()
            ds_path = getattr(eval_cfg, "dataset_path", None) or ds_path

        dataset = self.load_dataset(ds_path)

        # Build retriever from config (with override)
        ret_id = retriever_override or "sqlite_hybrid_rrf"
        if not retriever_override and cfg and hasattr(cfg, "retriever"):
            ret_id = getattr(cfg.retriever, "strategy", ret_id)
        if ret_id not in RETRIEVER_REGISTRY:
            ret_id = "sqlite_hybrid_rrf"
        retriever = RETRIEVER_REGISTRY[ret_id](
            db_path=cfg.index.db_path, strategy_id=ret_id,
        )

        # Build ranker from config (with override)
        ranker_id = ranker_override or "passthrough"
        if not ranker_override and cfg and hasattr(cfg, "ranker"):
            ranker_id = getattr(cfg.ranker, "strategy", ranker_id)
        if ranker_id not in RANKER_REGISTRY:
            ranker_id = "passthrough"
        ranker_kwargs = {}
        if cfg and hasattr(cfg, "ranker"):
            model = getattr(cfg.ranker, "model", None)
            if model:
                ranker_kwargs["model_name"] = model
        ranker = RANKER_REGISTRY[ranker_id](**ranker_kwargs)

        # Build embed function
        embed_fn = None
        if cfg and hasattr(cfg, "embedder"):
            try:
                from codesearch.embedders import EMBEDDER_REGISTRY
                embedder_cls = EMBEDDER_REGISTRY.get(cfg.embedder.model_id)
                if embedder_cls:
                    embedder = embedder_cls(cfg.embedder)
                    embed_fn = lambda q: embedder.embed_single(q, f"query:{q}")
            except Exception:
                pass

        result = self.run_eval(
            retriever=retriever,
            ranker=ranker,
            dataset=dataset,
            embed_fn=embed_fn,
            top_k_rank=top_k_override or 10,
            config={"retriever": ret_id, "ranker": ranker_id, "top_k": top_k_override or 10},
        )

        # Format as dict for the route/CLI
        metrics = {
            "mrr": result.mrr_score,
            "ndcg_at_5": result.ndcg_at_5,
            "ndcg_at_10": result.ndcg_at_10,
            "recall_at_10": result.recall_at_10,
            "recall_at_100": result.recall_at_100,
            "precision_at_10": result.precision_at_10,
        }

        per_query_type = result.metrics_by_category

        # Persist to metadata DB if provided (works from CLI and programmatic use)
        if metadata_db is not None:
            try:
                config_snapshot = {
                    "retriever": ret_id,
                    "ranker": ranker_id,
                    "top_k": top_k_override or 10,
                }
                eval_run_id = metadata_db.create_eval_run(
                    config_snapshot=config_snapshot,
                    dataset_version=dataset.version,
                )
                metadata_db.complete_eval_run(
                    eval_run_id,
                    status="completed",
                    metrics_json=metrics,
                    per_query_json=per_query_type,
                )
            except Exception:
                pass  # Don't fail eval because of DB issues

        return {
            "metrics": metrics,
            "per_query_type": per_query_type,
            "result": result,
            "comparison": None,  # TODO: implement comparison
        }

    # -- Dataset loading ------------------------------------------------------

    @staticmethod
    def load_dataset(path: str | Path) -> EvalDataset:
        """Parse ``eval/dataset.json`` into an ``EvalDataset``."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))

        queries: list[EvalQuery] = []
        for q in raw["queries"]:
            expected = [
                ExpectedResult(
                    file_path=er["file_path"],
                    function_or_class=er.get("function_or_class", ""),
                    relevance=er["relevance"],
                    notes=er.get("notes", ""),
                    verified=er.get("verified", False),
                )
                for er in q.get("expected_results", [])
            ]
            queries.append(
                EvalQuery(
                    query_id=q["query_id"],
                    query_text=q["query_text"],
                    category=q["category"],
                    target_repos=q.get("target_repos", []),
                    expected_results=expected,
                    notes=q.get("notes", ""),
                )
            )

        return EvalDataset(
            version=raw.get("version", "1.0"),
            created_at=raw.get("created_at", ""),
            queries=queries,
        )

    # -- Eval run -------------------------------------------------------------

    def run_eval(
        self,
        retriever: RetrieverStrategy,
        ranker: RankerStrategy,
        dataset: EvalDataset,
        *,
        embed_fn: Any | None = None,
        top_k_retrieve: int = 100,
        top_k_rank: int = 10,
        config: dict[str, Any] | None = None,
    ) -> EvalResult:
        """Execute every query in *dataset*, collect results, compute metrics.

        Parameters
        ----------
        retriever / ranker:
            Strategy instances to evaluate.
        dataset:
            Parsed eval dataset.
        embed_fn:
            Optional ``(str) -> list[float]`` to produce query vectors.
            If *None*, ``query_vector`` is passed as *None* to the retriever
            (suitable for BM25-only strategies).
        top_k_retrieve:
            How many candidates the retriever returns.
        top_k_rank:
            How many results the ranker outputs.
        config:
            Arbitrary snapshot dict stored for reproducibility.
        """
        config = config or {}
        query_results: list[QueryEvalResult] = []

        for eq in dataset.queries:
            t0 = time.perf_counter()

            # Embed query
            query_vector: list[float] | None = None
            if embed_fn is not None:
                query_vector = embed_fn(eq.query_text)

            # Retrieve
            repo_filter = eq.target_repos[0] if eq.target_repos else None
            candidates = retriever.retrieve(
                eq.query_text,
                query_vector,
                top_k=top_k_retrieve,
                repo_id=repo_filter,
            )

            # Rerank
            reranked = ranker.rank(eq.query_text, candidates, top_k=top_k_rank)

            latency_ms = (time.perf_counter() - t0) * 1000

            # Map results to relevance judgments
            # Build a lookup: file_path → max relevance
            relevance_map: dict[str, int] = {}
            for er in eq.expected_results:
                key = er.file_path
                relevance_map[key] = max(relevance_map.get(key, 0), er.relevance)

            ranked: list[Result] = []
            first_relevant_rank: int | None = None
            for i, sc in enumerate(reranked):
                rel = relevance_map.get(sc.chunk.file_path, 0)
                ranked.append((sc.chunk.chunk_id, rel))
                if rel >= 2 and first_relevant_rank is None:
                    first_relevant_rank = i + 1

            ideal_rels = [er.relevance for er in eq.expected_results]

            query_results.append(
                QueryEvalResult(
                    query_id=eq.query_id,
                    query_text=eq.query_text,
                    category=eq.category,
                    target_repos=eq.target_repos,
                    ranked_results=ranked,
                    ideal_relevances=ideal_rels,
                    first_relevant_rank=first_relevant_rank,
                    latency_ms=latency_ms,
                )
            )

        # -- Compute aggregate metrics ----------------------------------------
        all_ranked = [qr.ranked_results for qr in query_results]
        all_ideal = [qr.ideal_relevances for qr in query_results]

        result = EvalResult(
            run_id=str(uuid.uuid4()),
            config_snapshot=config,
            dataset_version=dataset.version,
            timestamp=datetime.now(timezone.utc).isoformat(),
            query_results=query_results,
            mrr_score=mrr(all_ranked),
            ndcg_at_5=ndcg(all_ranked, all_ideal, k=5),
            ndcg_at_10=ndcg(all_ranked, all_ideal, k=10),
            recall_at_10=recall_at_k(all_ranked, all_ideal, k=10),
            recall_at_100=recall_at_k(all_ranked, all_ideal, k=100),
            precision_at_10=precision_at_k(all_ranked, k=10),
        )

        # -- Per-category breakdown -------------------------------------------
        categories = {qr.category for qr in query_results}
        for cat in sorted(categories):
            cat_qrs = [qr for qr in query_results if qr.category == cat]
            cat_ranked = [qr.ranked_results for qr in cat_qrs]
            cat_ideal = [qr.ideal_relevances for qr in cat_qrs]
            result.metrics_by_category[cat] = {
                "count": len(cat_qrs),
                "mrr": mrr(cat_ranked),
                "ndcg@5": ndcg(cat_ranked, cat_ideal, k=5),
                "ndcg@10": ndcg(cat_ranked, cat_ideal, k=10),
                "recall@10": recall_at_k(cat_ranked, cat_ideal, k=10),
                "precision@10": precision_at_k(cat_ranked, k=10),
            }

        # -- Per-repo breakdown -----------------------------------------------
        repos: set[str] = set()
        for qr in query_results:
            repos.update(qr.target_repos)
        for repo in sorted(repos):
            repo_qrs = [qr for qr in query_results if repo in qr.target_repos]
            repo_ranked = [qr.ranked_results for qr in repo_qrs]
            repo_ideal = [qr.ideal_relevances for qr in repo_qrs]
            result.metrics_by_repo[repo] = {
                "count": len(repo_qrs),
                "mrr": mrr(repo_ranked),
                "ndcg@5": ndcg(repo_ranked, repo_ideal, k=5),
                "ndcg@10": ndcg(repo_ranked, repo_ideal, k=10),
                "recall@10": recall_at_k(repo_ranked, repo_ideal, k=10),
                "precision@10": precision_at_k(repo_ranked, k=10),
            }

        # -- Per-repo × per-category matrix -----------------------------------
        for repo in sorted(repos):
            for cat in sorted(categories):
                rc_qrs = [
                    qr for qr in query_results
                    if repo in qr.target_repos and qr.category == cat
                ]
                if not rc_qrs:
                    continue
                rc_ranked = [qr.ranked_results for qr in rc_qrs]
                rc_ideal = [qr.ideal_relevances for qr in rc_qrs]
                key = f"{repo}:{cat}"
                result.metrics_by_repo_category[key] = {
                    "count": len(rc_qrs),
                    "mrr": mrr(rc_ranked),
                    "ndcg@5": ndcg(rc_ranked, rc_ideal, k=5),
                    "ndcg@10": ndcg(rc_ranked, rc_ideal, k=10),
                    "recall@10": recall_at_k(rc_ranked, rc_ideal, k=10),
                    "precision@10": precision_at_k(rc_ranked, k=10),
                }

        # -- Latency percentiles ----------------------------------------------
        latencies = sorted(qr.latency_ms for qr in query_results)
        if latencies:
            result.latency_p50_ms = _percentile(latencies, 50)
            result.latency_p95_ms = _percentile(latencies, 95)
            result.latency_p99_ms = _percentile(latencies, 99)

        return result

    # -- Comparison -----------------------------------------------------------

    @staticmethod
    def compare(a: EvalResult, b: EvalResult) -> str:
        """Produce a human-readable delta table comparing two eval runs."""
        lines: list[str] = [
            f"Comparison: {a.run_id[:8]} vs {b.run_id[:8]}",
            f"Dataset version: {a.dataset_version}",
            f"Queries: {len(a.query_results)}",
            "",
            f"{'Metric':<20} {'Run A':>10} {'Run B':>10} {'Delta':>10}",
            "-" * 54,
        ]

        metrics = [
            ("MRR", a.mrr_score, b.mrr_score),
            ("NDCG@5", a.ndcg_at_5, b.ndcg_at_5),
            ("NDCG@10", a.ndcg_at_10, b.ndcg_at_10),
            ("Recall@10", a.recall_at_10, b.recall_at_10),
            ("Recall@100", a.recall_at_100, b.recall_at_100),
            ("Precision@10", a.precision_at_10, b.precision_at_10),
            ("Latency p50 (ms)", a.latency_p50_ms, b.latency_p50_ms),
            ("Latency p95 (ms)", a.latency_p95_ms, b.latency_p95_ms),
        ]

        for name, va, vb in metrics:
            delta = vb - va
            sign = "+" if delta >= 0 else ""
            lines.append(f"{name:<20} {va:>10.4f} {vb:>10.4f} {sign}{delta:>9.4f}")

        # Per-category breakdown
        all_cats = sorted(
            set(a.metrics_by_category.keys()) | set(b.metrics_by_category.keys())
        )
        if all_cats:
            lines.append("")
            lines.append("Per category (MRR / NDCG@10):")
            for cat in all_cats:
                ma = a.metrics_by_category.get(cat, {})
                mb = b.metrics_by_category.get(cat, {})
                mrr_a = ma.get("mrr", 0.0)
                mrr_b = mb.get("mrr", 0.0)
                ndcg_a = ma.get("ndcg@10", 0.0)
                ndcg_b = mb.get("ndcg@10", 0.0)
                lines.append(
                    f"  {cat:<16} MRR {mrr_a:.3f}→{mrr_b:.3f} "
                    f"({'+' if mrr_b - mrr_a >= 0 else ''}{mrr_b - mrr_a:.3f})  "
                    f"NDCG@10 {ndcg_a:.3f}→{ndcg_b:.3f} "
                    f"({'+' if ndcg_b - ndcg_a >= 0 else ''}{ndcg_b - ndcg_a:.3f})"
                )

        # Per-repo breakdown
        all_repos = sorted(
            set(a.metrics_by_repo.keys()) | set(b.metrics_by_repo.keys())
        )
        if all_repos:
            lines.append("")
            lines.append("Per repo (MRR / NDCG@10):")
            for repo in all_repos:
                ma = a.metrics_by_repo.get(repo, {})
                mb = b.metrics_by_repo.get(repo, {})
                mrr_a = ma.get("mrr", 0.0)
                mrr_b = mb.get("mrr", 0.0)
                ndcg_a = ma.get("ndcg@10", 0.0)
                ndcg_b = mb.get("ndcg@10", 0.0)
                lines.append(
                    f"  {repo:<16} MRR {mrr_a:.3f}→{mrr_b:.3f} "
                    f"({'+' if mrr_b - mrr_a >= 0 else ''}{mrr_b - mrr_a:.3f})  "
                    f"NDCG@10 {ndcg_a:.3f}→{ndcg_b:.3f} "
                    f"({'+' if ndcg_b - ndcg_a >= 0 else ''}{ndcg_b - ndcg_a:.3f})"
                )

        return "\n".join(lines)

    # -- Reporting ------------------------------------------------------------

    @staticmethod
    def print_report(result: EvalResult) -> None:
        """Print a summary report to stdout."""
        print(f"Eval Run: {result.run_id[:8]}")
        print(f"Dataset:  {result.dataset_version}")
        print(f"Queries:  {len(result.query_results)}")
        print(f"Time:     {result.timestamp}")
        print()
        print(f"  MRR:           {result.mrr_score:.4f}")
        print(f"  NDCG@5:        {result.ndcg_at_5:.4f}")
        print(f"  NDCG@10:       {result.ndcg_at_10:.4f}")
        print(f"  Recall@10:     {result.recall_at_10:.4f}")
        print(f"  Recall@100:    {result.recall_at_100:.4f}")
        print(f"  Precision@10:  {result.precision_at_10:.4f}")
        print(f"  Latency p50:   {result.latency_p50_ms:.1f} ms")
        print(f"  Latency p95:   {result.latency_p95_ms:.1f} ms")

        if result.metrics_by_category:
            print()
            print("Per category:")
            for cat, m in sorted(result.metrics_by_category.items()):
                print(f"  {cat} (n={m.get('count', '?')}): "
                      f"MRR={m.get('mrr', 0):.3f}  "
                      f"NDCG@10={m.get('ndcg@10', 0):.3f}  "
                      f"Recall@10={m.get('recall@10', 0):.3f}")

        if result.metrics_by_repo:
            print()
            print("Per repo:")
            for repo, m in sorted(result.metrics_by_repo.items()):
                print(f"  {repo} (n={m.get('count', '?')}): "
                      f"MRR={m.get('mrr', 0):.3f}  "
                      f"NDCG@10={m.get('ndcg@10', 0):.3f}  "
                      f"Recall@10={m.get('recall@10', 0):.3f}")

        if result.metrics_by_repo_category:
            print()
            print("Per repo × category:")
            for key, m in sorted(result.metrics_by_repo_category.items()):
                print(f"  {key} (n={m.get('count', '?')}): "
                      f"MRR={m.get('mrr', 0):.3f}  "
                      f"NDCG@10={m.get('ndcg@10', 0):.3f}  "
                      f"Recall@10={m.get('recall@10', 0):.3f}")

    # -- Serialization --------------------------------------------------------

    @staticmethod
    def result_to_json(result: EvalResult) -> str:
        """Serialize an EvalResult to JSON for storage."""
        return json.dumps(
            {
                "run_id": result.run_id,
                "config_snapshot": result.config_snapshot,
                "dataset_version": result.dataset_version,
                "timestamp": result.timestamp,
                "metrics": {
                    "mrr": result.mrr_score,
                    "ndcg@5": result.ndcg_at_5,
                    "ndcg@10": result.ndcg_at_10,
                    "recall@10": result.recall_at_10,
                    "recall@100": result.recall_at_100,
                    "precision@10": result.precision_at_10,
                },
                "metrics_by_category": result.metrics_by_category,
                "metrics_by_repo": result.metrics_by_repo,
                "metrics_by_repo_category": result.metrics_by_repo_category,
                "latency": {
                    "p50_ms": result.latency_p50_ms,
                    "p95_ms": result.latency_p95_ms,
                    "p99_ms": result.latency_p99_ms,
                },
                "query_count": len(result.query_results),
            },
            indent=2,
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _percentile(sorted_values: list[float], pct: float) -> float:
    """Compute the *pct*-th percentile from a pre-sorted list."""
    if not sorted_values:
        return 0.0
    idx = (pct / 100) * (len(sorted_values) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = idx - lo
    return sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo])
