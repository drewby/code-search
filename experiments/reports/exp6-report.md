# EXP-6: LLM Summary Enrichment

## Summary

| Metric | Baseline (EXP-1) | Previous Best (EXP-4) | This Experiment | vs Baseline | vs Best |
|--------|-------------------|-----------------------|-----------------|-------------|---------|
| MRR | 0.1152 | 0.1369 | **0.1448** | +25.7% | +5.8% |
| NDCG@10 | 0.1081 | 0.1245 | **0.1374** | +27.1% | +10.4% |
| Recall@10 | 0.5273 | 0.6152 | **0.7061** | +33.9% | +14.8% |

## Hypothesis

LLM-generated natural language summaries of code chunks improve recall for conceptual queries by bridging the vocabulary gap between NL queries and source code. The summary_vector captures semantic intent that raw code embeddings miss.

## Result: CONFIRMED

Summary enrichment produced the largest improvement of any single intervention. All three primary metrics improved substantially over both the absolute baseline and the previous best configuration.

## Analysis

- **Recall is the standout**: +33.9% over baseline means we're finding 70% of relevant results vs 53% before. The summary vectors let the retriever match conceptual queries that have zero lexical overlap with code.
- **Compounding effect**: This experiment combined three improvements (summary enrichment + hybrid RRF with 3 signals + cross-encoder), so the gain is partially from prior wins. The marginal gain from adding summaries on top of EXP-4's config is +5.8% MRR and +14.8% Recall.
- **Cost trade-off**: Summary generation required ~1700 LLM calls (gpt-4o-mini) during indexing. At ~$0.15/1M input tokens, this is negligible for the corpus size. Adds ~60 minutes to full re-index.
- **Three-signal RRF**: The `sqlite_hybrid_rrf_summary` retriever fuses BM25 + content_vector + summary_vector via RRF. Each signal catches different query types.

## Configuration

- Retriever: `sqlite_hybrid_rrf_summary` (BM25 + content_vector + summary_vector, RRF fusion)
- Ranker: `cross_encoder` (ms-marco-MiniLM-L-6-v2)
- Enrichments: `identity` (code embedding) + `summary` (gpt-4o-mini NL descriptions)
- Embedding model: text-embedding-3-small (1536 dims)

## Cost & Performance

- Pipeline duration: ~62 minutes (1709 chunks, 2 repos)
- API calls: 3180 embedding calls + ~1700 LLM calls (summary generation)
- LLM model: gpt-4o-mini (cheapest option, sufficient quality)
- Retry logic needed: Yes — rate limits at ~500 RPM required exponential backoff
- Estimated cost: <$0.50 total

## Next Steps

- **Vector-only experiment (EXP-5 retry)**: Now that credentials work, test pure vector retrieval as a comparison point
- **File-level summaries**: Current summaries describe individual functions. A file-level summary could help "which file handles X?" queries
- **Embedding model upgrade**: Try text-embedding-3-large to see if higher-dim embeddings improve vector retrieval quality
- **RRF weight tuning**: Current RRF uses equal weights (k=60). Tuning per-signal weights could extract more from the three signals
