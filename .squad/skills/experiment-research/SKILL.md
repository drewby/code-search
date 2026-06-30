---
name: "experiment-research"
description: "Research prior experiments and identify the next high-value experiment to run"
domain: "search-quality, ml-experiments"
confidence: "high"
source: "earned — 6 experiments completed with measurable improvements"
---

## Context

Before running any new experiment, research what has been tried, what worked, what didn't, and what the most impactful next step is. This avoids repeating failed approaches and ensures experiments build on each other.

## When This Applies

- User asks "what should we try next?" or "can we experiment with X?"
- Starting a new experiment cycle
- Reviewing experiment results and deciding next steps

## Research Process

### Step 1: Gather Prior Results

Query the experiments table in the metadata database:

```sql
SELECT name, hypothesis, changes, outcome, metrics_json, baseline_metrics_json
FROM experiments ORDER BY created_at;
```

Build a comparison table of all completed experiments with key metrics (MRR, NDCG@10, Recall@10). Identify:
- Current best configuration (highest metrics)
- What interventions produced the largest improvements
- What failed or produced regressions
- What hasn't been tried yet

### Step 2: Identify Gaps and Opportunities

Check these sources for experiment ideas:

1. **Experiment backlog** — `docs/plan/experiments.md` or similar planning docs
2. **Architecture decisions** — `.squad/decisions.md` for planned but untested strategies
3. **Config capabilities** — What strategies exist in the registry but haven't been evaluated?
4. **Literature** — Common IR/RAG improvements: query expansion, chunk overlap tuning, hybrid weight tuning, re-ranking models, document structure features
5. **User prompt** — If the user suggested something specific, prioritize that

### Step 3: Rank Candidates

Score each candidate experiment on:

| Factor | Weight | Description |
|--------|--------|-------------|
| Expected impact | High | How much improvement is plausible based on literature/intuition? |
| Implementation effort | Medium | Config-only change vs. new code required |
| Risk of regression | Low | Could this make things worse? Is it safe to A/B? |
| Dependencies | Medium | Does this require new infra, models, or data? |

### Step 4: Recommend Next Experiment

Output a ranked list (top 3) with:
- **Name**: Short identifier (e.g., "EXP-7: Query expansion")
- **Hypothesis**: One sentence — what you expect to happen and why
- **Changes needed**: Config change, new code, new data, or combination
- **Estimated effort**: Config-only (minutes), Code change (hours), New capability (days)
- **Why now**: What makes this the right next step given current results

## Common Experiment Categories

| Category | Examples | Typical Impact |
|----------|----------|----------------|
| Retrieval strategy | BM25-only → vector-only → hybrid | High — fundamental architecture |
| Reranking | passthrough → cross-encoder → LLM-based | Medium-High — improves precision |
| Enrichment | identity → summary → docstring → file-level | High — bridges vocabulary gap |
| Chunking | fixed-size → AST-aware → sliding window | Medium — affects recall |
| Embedding model | small → large → fine-tuned | Medium — quality vs cost |
| Fusion weights | Equal RRF → weighted RRF → learned weights | Low-Medium — tuning |
| Query processing | Raw → expanded → decomposed | Medium — handles complex queries |
| Top-K tuning | 10 → 20 → 50 candidates before rerank | Low — diminishing returns |

## Anti-Patterns

- **Don't change multiple variables at once.** Each experiment should isolate one intervention. If you change the retriever AND the ranker, you can't attribute improvement.
- **Don't skip the baseline comparison.** Always measure against the established baseline AND the current best.
- **Don't ignore failed experiments.** A negative result is still a result — document why it failed.
- **Don't repeat an experiment without changing something.** If EXP-5 failed due to credentials, fix credentials and re-run — don't design a new experiment.
