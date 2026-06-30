#!/usr/bin/env python3
"""Experiment 6: LLM Summary Enrichment.

Hypothesis: Adding LLM-generated natural language summaries of code chunks
improves recall for conceptual queries where query terms don't appear in
the source code. The summary_vector captures semantic intent that raw code
embeddings miss.

Changes vs baseline:
- Adds "summary" enrichment (gpt-4o-mini generates 1-3 sentence descriptions)
- Embeds summaries into summary_vector field
- Uses sqlite_hybrid_rrf_summary retriever (BM25 + content_vector + summary_vector)
- Uses cross_encoder ranker (best performing from prior experiments)

Expected outcome: Higher recall@10 and MRR for conceptual queries,
with minimal regression on navigational queries.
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
    config_path = "configs/exp-summary-enrichment.yaml"
    cfg = load_config(config_path)
    meta_db = SQLiteMetadataStore(cfg.metadata_db)

    print("=" * 60)
    print("EXP-6: LLM Summary Enrichment")
    print("=" * 60)
    print(f"  Enrichments: identity + summary (gpt-4o-mini)")
    print(f"  Retriever:   sqlite_hybrid_rrf_summary")
    print(f"  Ranker:      cross_encoder")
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

    # Step 3: Compare with baseline (EXP-1: BM25 + passthrough)
    baseline_metrics = {
        "mrr": 0.1152,
        "ndcg_at_10": 0.1081,
        "recall_at_10": 0.5273,
    }
    print("Step 3: Comparison vs Baseline (EXP-1)")
    print("-" * 60)
    for k, base_val in baseline_metrics.items():
        new_val = metrics.get(k, 0)
        delta = new_val - base_val
        pct = (delta / base_val * 100) if base_val else 0
        arrow = "↑" if delta > 0 else "↓" if delta < 0 else "="
        print(f"  {k:12s}: {base_val:.4f} → {new_val:.4f}  ({arrow} {abs(pct):.1f}%)")
    print()

    # Step 4: Record experiment
    print("Step 4: Recording experiment...")
    # Use the smoke-test meta DB to record the experiment alongside others
    main_meta = SQLiteMetadataStore("./data/smoke-test-meta.db")
    main_meta._ensure_query_tables()

    exp_data = {
        "name": "EXP-6: Summary enrichment",
        "hypothesis": "LLM-generated code summaries improve recall for conceptual queries by bridging the vocabulary gap between NL queries and code.",
        "changes": "Added summary enrichment (gpt-4o-mini) + summary_vector embedding + sqlite_hybrid_rrf_summary retriever + cross_encoder ranker",
        "config": {
            "enrichments": ["identity", "summary"],
            "retriever": "sqlite_hybrid_rrf_summary",
            "ranker": "cross_encoder",
            "summary_model": "gpt-4o-mini",
        },
        "baseline_run_id": None,
    }

    # Record experiment directly to the smoke-test-meta DB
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
        "improved" if metrics["mrr"] > baseline_metrics["mrr"] else "regressed",
        json.dumps(metrics),
        json.dumps(baseline_metrics),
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
