---
name: "experiment-execution"
description: "Plan, execute, and analyze search quality experiments end-to-end"
domain: "search-quality, ml-experiments, evaluation"
confidence: "high"
source: "earned — 6 experiments completed with established patterns"
---

## Context

This skill covers the full experiment lifecycle: hypothesis documentation, planning implementation, executing the pipeline + eval, and producing an analysis report. Every experiment follows the same structure for reproducibility.

## When This Applies

- A next experiment has been identified (via experiment-research skill)
- User says "run experiment X" or "test if Y improves search"
- Following up on a research phase with execution

## Phase 1: Hypothesis & Planning

### Document the Experiment

Create `experiments/exp{N}_{slug}.py` with a module docstring containing:

```python
"""Experiment {N}: {Title}.

Hypothesis: {One clear sentence stating what you expect and why.}

Changes vs baseline:
- {Change 1}
- {Change 2}

Expected outcome: {What metrics should improve and by roughly how much.}
"""
```

### Plan the Implementation

Determine what's needed (check ALL that apply):

| Need | Action | Examples |
|------|--------|----------|
| Config change only | Create new YAML in `configs/` | Different retriever, ranker, top_k |
| New enrichment | Implement in `src/codesearch/enrichers/` | Summary, docstring, file-level |
| New retriever | Implement in `src/codesearch/search/` | New fusion strategy |
| New ranker | Implement in `src/codesearch/search/ranker.py` | Different rerank model |
| Registry entry | Add to `__init__.py` registries | New strategy ID |
| New dependency | Add to `pyproject.toml` or install | sentence-transformers, etc. |
| Separate DB | Use isolated DB to avoid corrupting main data | Large or risky experiments |

### Create the Config

New experiment configs go in `configs/exp-{slug}.yaml`. Copy from the current best config and modify only the experimental variable:

```yaml
# configs/exp-{slug}.yaml
# Based on: {base config}
# Changed: {what's different}
repos: ...  # same repos as baseline
index:
  db_path: ./data/exp-{slug}.db      # ISOLATE from main DB
metadata_db: ./data/exp-{slug}-meta.db  # separate metadata
retriever:
  strategy: {experimental_strategy}
ranker:
  strategy: {experimental_ranker}
```

**IMPORTANT**: Use a separate `db_path` and `metadata_db` for experiments that involve re-indexing. This protects the main database from corruption if the experiment is interrupted.

## Phase 2: Implementation

### Code Changes (if needed)

1. Implement the new component following the Strategy Pattern (Protocol + Registry)
2. Register it with the appropriate registry
3. Verify it works on a single item before running the full pipeline
4. Add retry logic for any external API calls (rate limits are common)

### Pre-Flight Check

Before the full run:
```python
# Quick sanity check — process 1-2 items
cfg = load_config('configs/exp-{slug}.yaml')
# ... verify the new component works on a small sample
```

## Phase 3: Execution

### Experiment Script Structure

Every experiment script follows this template:

```python
#!/usr/bin/env python3
"""Experiment N: Title. (docstring with hypothesis)"""

import json, sys, os, logging, uuid
from pathlib import Path
from datetime import datetime, timezone

logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s')
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)
logging.getLogger('azure').setLevel(logging.WARNING)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
os.chdir(Path(__file__).resolve().parents[1])

from codesearch.config import load_config
from codesearch.pipeline import run_pipeline
from codesearch.eval import EvalHarness
from codesearch.local_db import SQLiteMetadataStore


def main():
    cfg = load_config("configs/exp-{slug}.yaml")
    meta_db = SQLiteMetadataStore(cfg.metadata_db)

    # Step 1: Run pipeline
    print("Step 1: Running pipeline...")
    run = run_pipeline(cfg, incremental=False, metadata_db=meta_db)
    summary = run.to_summary()
    # ... print summary

    if summary['status'] != 'completed':
        print("Pipeline failed — cannot run eval.")
        return 1

    # Step 2: Run evaluation
    print("Step 2: Running evaluation...")
    harness = EvalHarness(cfg)
    results = harness.run(metadata_db=cfg.metadata_db)
    metrics = results["metrics"]
    # ... print metrics

    # Step 3: Compare with baseline
    baseline_metrics = {"mrr": ..., "ndcg_at_10": ..., "recall_at_10": ...}
    # ... print comparison

    # Step 4: Record to main experiments DB
    main_meta = SQLiteMetadataStore("./data/smoke-test-meta.db")
    main_meta._ensure_query_tables()
    # ... INSERT INTO experiments

    return 0

if __name__ == "__main__":
    sys.exit(main())
```

### Running the Experiment

For long-running experiments (>5 minutes), run in background with unbuffered output:

```bash
source .env && PYTHONUNBUFFERED=1 nohup .venv/bin/python experiments/exp{N}_{slug}.py > /tmp/exp{N}.log 2>&1 &
echo $!  # save PID for monitoring
```

Monitor progress:
```bash
tail -f /tmp/exp{N}.log
grep "Progress:" /tmp/exp{N}.log | tail -5
ps -p $PID -o etime,rss --no-headers  # check it's alive
```

### Memory Considerations

- Large experiments with embedding models consume significant memory
- If the dev server competes for memory, stop it during the experiment
- PyTorch-based rerankers (cross-encoder) add ~200-400MB RSS
- Consider running without `--reload` flag on the server (avoids fork = 2x memory)

## Phase 4: Analysis & Reporting

### Generate the Report

After the experiment completes, create `experiments/reports/exp{N}-report.md`:

```markdown
# EXP-{N}: {Title}

## Summary
| Metric | Baseline (EXP-1) | Previous Best | This Experiment | vs Baseline | vs Best |
|--------|-------------------|---------------|-----------------|-------------|---------|
| MRR | {val} | {val} | {val} | {+/-}% | {+/-}% |
| NDCG@10 | {val} | {val} | {val} | {+/-}% | {+/-}% |
| Recall@10 | {val} | {val} | {val} | {+/-}% | {+/-}% |

## Hypothesis
{Restate the hypothesis}

## Result: {CONFIRMED / REJECTED / PARTIAL}
{1-2 sentence verdict}

## Analysis
- {Key observation 1}
- {Key observation 2}
- {What this means for the system}

## Configuration
- Retriever: {strategy}
- Ranker: {strategy}
- Enrichments: {list}
- Model: {embedding model}

## Cost & Performance
- Pipeline duration: {time}
- API calls: {count} (embedding: {N}, LLM: {N})
- Estimated cost: ${amount}

## Next Steps
- {Recommendation 1 based on results}
- {Recommendation 2}
```

### Comparison Rules

Always compare against TWO baselines:
1. **EXP-1** (absolute baseline) — shows total improvement from all interventions
2. **Previous best** — shows marginal improvement from this specific change

### Interpreting Results

| Change | Interpretation |
|--------|---------------|
| MRR ↑ >10% | Strong improvement — the intervention works |
| MRR ↑ 3-10% | Modest improvement — worth keeping, may compound |
| MRR ± 3% | No significant change — intervention is neutral |
| MRR ↓ >3% | Regression — investigate why |
| Recall ↑, MRR ↓ | Finding more results but ranking them poorly — add reranking |
| MRR ↑, Recall flat | Better ranking of same results — ceiling hit on recall |

### Record to Experiments DB

Every completed experiment MUST be recorded to the main metadata DB (`smoke-test-meta.db`) so it appears in the dashboard. Required fields:
- `experiment_id`, `name`, `hypothesis`, `changes`
- `config_json` (the experimental config choices)
- `status` ("completed" | "failed")
- `outcome` (human-readable summary with deltas)
- `metrics_json`, `baseline_metrics_json`
- `created_at`, `completed_at`

## Anti-Patterns

- **Don't run without a hypothesis.** Every experiment needs a falsifiable prediction.
- **Don't skip recording failures.** Failed experiments prevent repeating mistakes.
- **Don't corrupt the main DB.** Use separate DBs for experiments that re-index.
- **Don't ignore the eval harness.** Manual inspection is not a substitute for metrics.
- **Don't forget the environment.** `source .env` is required for Azure credentials.
- **Don't kill experiments mid-write.** This corrupts SQLite. Let the pipeline flush.
