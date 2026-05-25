"""Evaluation metrics for retrieval quality.

All functions operate on ranked result lists and relevance judgments.
Metrics follow standard IR definitions.  The MRR relevance threshold
is ≥ 2 (marginal results at 1 don't count as "found").
"""

from __future__ import annotations

import math
from typing import Sequence


# ---------------------------------------------------------------------------
# Types used by the metrics
# ---------------------------------------------------------------------------
# A "result" is (chunk_id, relevance_score).  Scores are 0-3 graded.
# The caller maps retrieved ScoredChunks to relevance via the eval dataset.

Result = tuple[str, int]  # (chunk_id, relevance_score)


# ---------------------------------------------------------------------------
# Mean Reciprocal Rank
# ---------------------------------------------------------------------------

def mrr(
    ranked_results: Sequence[Sequence[Result]],
    *,
    relevance_threshold: int = 2,
) -> float:
    """Mean Reciprocal Rank across a set of queries.

    Parameters
    ----------
    ranked_results:
        Outer list = queries.  Inner list = ranked (chunk_id, relevance)
        tuples for that query, best first.
    relevance_threshold:
        Minimum relevance score to count as "found".  Default 2 (per
        search-retrieval doc — marginal results don't count).
    """
    if not ranked_results:
        return 0.0

    rr_sum = 0.0
    for results in ranked_results:
        for rank_0, (_cid, rel) in enumerate(results):
            if rel >= relevance_threshold:
                rr_sum += 1.0 / (rank_0 + 1)
                break
        # else: reciprocal rank = 0 (no relevant result found)

    return rr_sum / len(ranked_results)


# ---------------------------------------------------------------------------
# Normalized Discounted Cumulative Gain
# ---------------------------------------------------------------------------

def _dcg(relevances: Sequence[int], k: int) -> float:
    """Discounted Cumulative Gain at cutoff *k*."""
    return sum(
        rel / math.log2(i + 2)  # i+2 because log2(1) = 0
        for i, rel in enumerate(relevances[:k])
    )


def ndcg(
    ranked_results: Sequence[Sequence[Result]],
    ideal_relevances: Sequence[Sequence[int]],
    k: int = 10,
) -> float:
    """Normalized Discounted Cumulative Gain @ k.

    Parameters
    ----------
    ranked_results:
        Per-query ranked lists of (chunk_id, relevance).
    ideal_relevances:
        Per-query list of *all* known relevance scores for the query
        (used to compute the ideal DCG).  These do NOT need to be sorted.
    k:
        Cutoff depth.
    """
    if not ranked_results:
        return 0.0

    ndcg_sum = 0.0
    for results, ideal_rels in zip(ranked_results, ideal_relevances):
        actual_rels = [rel for _, rel in results[:k]]
        dcg = _dcg(actual_rels, k)

        # Merge pre-defined ideal relevances with any positive relevances
        # found in actual results.  This handles coarse-grained ground truth
        # (file-level relevance) where multiple chunks from the same file all
        # receive relevance, producing more relevant hits than the expected
        # list contains.  Without this, actual DCG can exceed ideal DCG,
        # yielding NDCG > 1.0.
        retrieved_rels = [rel for _, rel in results if rel > 0]
        all_known_rels = list(ideal_rels) + retrieved_rels
        sorted_ideal = sorted(all_known_rels, reverse=True)
        idcg = _dcg(sorted_ideal, k)

        ndcg_sum += (dcg / idcg) if idcg > 0 else 0.0

    return ndcg_sum / len(ranked_results)


# ---------------------------------------------------------------------------
# Recall @ K
# ---------------------------------------------------------------------------

def recall_at_k(
    ranked_results: Sequence[Sequence[Result]],
    ideal_relevances: Sequence[Sequence[int]],
    k: int = 100,
    *,
    relevance_threshold: int = 1,
) -> float:
    """Recall @ K — fraction of relevant documents found in the top-k.

    Parameters
    ----------
    ranked_results:
        Per-query ranked lists.
    ideal_relevances:
        Per-query list of all known relevance scores.
    k:
        Cutoff depth.
    relevance_threshold:
        Minimum relevance to count as "relevant".
    """
    if not ranked_results:
        return 0.0

    recall_sum = 0.0
    for results, ideal_rels in zip(ranked_results, ideal_relevances):
        total_relevant = sum(1 for r in ideal_rels if r >= relevance_threshold)
        if total_relevant == 0:
            recall_sum += 0.0
            continue

        found = sum(1 for _, rel in results[:k] if rel >= relevance_threshold)
        recall_sum += found / total_relevant

    return recall_sum / len(ranked_results)


# ---------------------------------------------------------------------------
# Precision @ K
# ---------------------------------------------------------------------------

def precision_at_k(
    ranked_results: Sequence[Sequence[Result]],
    k: int = 10,
    *,
    relevance_threshold: int = 1,
) -> float:
    """Precision @ K — fraction of top-k results that are relevant.

    Parameters
    ----------
    ranked_results:
        Per-query ranked lists.
    k:
        Cutoff depth.
    relevance_threshold:
        Minimum relevance to count as "relevant".
    """
    if not ranked_results:
        return 0.0

    prec_sum = 0.0
    for results in ranked_results:
        top = results[:k]
        if not top:
            continue
        relevant_in_top = sum(1 for _, rel in top if rel >= relevance_threshold)
        prec_sum += relevant_in_top / k

    return prec_sum / len(ranked_results)
