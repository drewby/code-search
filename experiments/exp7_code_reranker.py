#!/usr/bin/env python3
"""Experiment 7: Code-Aware Cross-Encoder Reranking.

Hypothesis: A code-aware cross-encoder reranker (mixedbread-ai/mxbai-rerank-base-v2)
produces better relevance rankings than the general-purpose ms-marco-MiniLM-L-6-v2
model used in EXP-6, because it has been trained on code-related content and
understands programming semantics.

Changes vs EXP-6:
- Ranker model: mixedbread-ai/mxbai-rerank-base-v2 (replaces ms-marco-MiniLM-L-6-v2)
- All other pipeline settings identical (same enrichments, retriever, embedder)

Expected outcome: Improved MRR and NDCG@10 over EXP-6 baseline due to
better code understanding in the reranking stage.
"""

import json
import sys
import os
import logging
from pathlib import Path
from datetime import datetime, timezone

# Enable progress logging
logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s')
# Quiet noisy HTTP loggers
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)
logging.getLogger('azure').setLevel(logging.WARNING)

# Ensure the source is importable
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.chdir(Path(__file__).resolve().parents[1])

from codesearch.config import load_config
from codesearch.pipeline import run_pipeline
from codesearch.eval import EvalHarness
from codesearch.local_db import SQLiteMetadataStore


def main():
    config_path = "configs/exp7-code-reranker.yaml"
    cfg = load_config(config_path)
    meta_db = SQLiteMetadataStore(cfg.metadata_db)

    print("=" * 60)
    print("EXP-7: Code-Aware Cross-Encoder Reranking")
    print("=" * 60)
    print(f"  Enrichments: identity + summary (gpt-4o-mini)")
    print(f"  Retriever:   sqlite_hybrid_rrf_summary")
    print(f"  Ranker:      cross_encoder ({cfg.ranker.model})")
    print(f"  Index DB:    {cfg.index.db_path}")
    print()

    # Step 1: Run pipeline (index with summary enrichment)
    print("Step 1: Running pipeline with summary enrichment...")
    print("-" * 60)
    run = run_pipeline(cfg, incremental=False, metadata_db=meta_db)
    summary = run.to_summary()
    print(f"  Status:     {summary['status']}")
    print(f"  Files:      {summary['files_processed']}")
    print(f"  Chunks:     {summary['chunks_created']}")
    print(f"  Embeddings: {summary['embeddings_computed']} new, {summary['embeddings_cached']} cached")
    if summary['errors']:
        print(f"  Errors:     {len(summary['errors'])}")
        for e in summary['errors'][:5]:
            print(f"    - {e}")
    print()

    if summary['status'] != 'completed':
        print("Pipeline failed — cannot run eval.")
        return 1

    # Step 2: Run evaluation
    print("Step 2: Running evaluation...")
    print("-" * 60)
    harness = EvalHarness(cfg)
    results = harness.run(metadata_db=meta_db)
    metrics = results["metrics"]

    print(f"  MRR:         {metrics['mrr']:.4f}")
    print(f"  NDCG@5:      {metrics['ndcg_at_5']:.4f}")
    print(f"  NDCG@10:     {metrics['ndcg_at_10']:.4f}")
    print(f"  Recall@10:   {metrics['recall_at_10']:.4f}")
    print(f"  Precision@10:{metrics['precision_at_10']:.4f}")
    print()

    # Step 3: Compare with EXP-6 baseline
    exp6_metrics = {
        "mrr": 0.1448,
        "ndcg_at_10": 0.1374,
        "recall_at_10": 0.7061,
    }
    print("Step 3: Comparison vs EXP-6 (ms-marco-MiniLM-L-6-v2)")
    print("-" * 60)
    for k, base_val in exp6_metrics.items():
        new_val = metrics.get(k, 0)
        delta = new_val - base_val
        pct = (delta / base_val * 100) if base_val else 0
        arrow = "↑" if delta > 0 else "↓" if delta < 0 else "="
        print(f"  {k:12s}: {base_val:.4f} → {new_val:.4f}  ({arrow} {abs(pct):.1f}%)")
    print()

    # Step 4: Record experiment
    print("Step 4: Recording experiment...")
    main_meta = SQLiteMetadataStore("./data/smoke-test-meta.db")
    main_meta._ensure_query_tables()

    exp_data = {
        "name": "EXP-7: Code-aware cross-encoder reranking",
        "hypothesis": "A code-aware cross-encoder (mxbai-rerank-base-v2) provides better ranking quality than the general-purpose ms-marco model for code search queries.",
        "changes": "Replaced ranker model: cross-encoder/ms-marco-MiniLM-L-6-v2 → mixedbread-ai/mxbai-rerank-base-v2",
        "config": {
            "enrichments": ["identity", "summary"],
            "retriever": "sqlite_hybrid_rrf_summary",
            "ranker": "cross_encoder",
            "ranker_model": "mixedbread-ai/mxbai-rerank-base-v2",
            "summary_model": "gpt-4o-mini",
        },
        "baseline_run_id": None,
    }

    import uuid
    exp_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    main_meta.conn.execute("""
        INSERT INTO experiments (
            experiment_id, name, hypothesis, changes, config_json,
            baseline_run_id, eval_run_id, status, outcome,
            metrics_json, baseline_metrics_json, created_at, completed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        exp_id,
        exp_data["name"],
        exp_data["hypothesis"],
        exp_data["changes"],
        json.dumps(exp_data["config"]),
        None,
        None,
        "completed",
        "improved" if metrics["mrr"] > exp6_metrics["mrr"] else "regressed",
        json.dumps(metrics),
        json.dumps(exp6_metrics),
        now,
        now,
    ))
    main_meta.conn.commit()
    print(f"  Recorded as experiment {exp_id[:8]}...")
    print()
    print("Done!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
