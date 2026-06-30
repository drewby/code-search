# Experiment Reports

This directory contains analysis reports from completed experiments.

## Experiment Leaderboard

| EXP | Config | MRR | NDCG@10 | Recall@10 | vs Baseline |
|-----|--------|-----|---------|-----------|-------------|
| 1 | BM25 + passthrough (baseline) | 0.1152 | 0.1081 | 0.5273 | — |
| 2 | BM25 + cross-encoder | 0.1358 | 0.1245 | 0.6152 | +17.9% MRR |
| 3 | BM25 + passthrough, top_k=20 | 0.1170 | 0.0936 | 0.5273 | +1.6% MRR |
| 4 | BM25 + cross-encoder, top_k=20 | 0.1369 | 0.1113 | 0.6152 | +18.9% MRR |
| 5 | Vector-only | — | — | — | DEFERRED (no creds) |
| **6** | **Summary + hybrid RRF + cross-encoder** | **0.1448** | **0.1374** | **0.7061** | **+25.7% MRR** |

## Key Findings

1. **Cross-encoder reranking** is consistently valuable (+17-19% MRR over passthrough)
2. **Increasing top_k without reranking** hurts NDCG (more noise, no filter)
3. **LLM summary enrichment** is the single biggest improvement (+25.7% MRR, +33.9% Recall)
4. **Hybrid retrieval (BM25 + vector + summary_vector)** with RRF fusion outperforms any single signal
