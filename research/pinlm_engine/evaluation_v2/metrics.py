from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence

from evaluation_v2.schemas import UserMetrics


def discounted_gain(relevance: int, rank: int) -> float:
    if rank < 1:
        raise ValueError("rank is one-based and must be positive")
    if relevance < 0:
        raise ValueError("relevance cannot be negative")
    return (2**relevance - 1) / math.log2(rank + 1)


def evaluate_top_k(
    ranked_movie_ids: Sequence[int],
    eligible_relevance: Mapping[int, int],
    *,
    k: int = 10,
) -> UserMetrics:
    if k <= 0:
        raise ValueError("k must be positive")
    if not eligible_relevance:
        raise ValueError("users without eligible positives must be skipped")
    if any(value <= 0 for value in eligible_relevance.values()):
        raise ValueError("eligible ground truth must contain positive relevance only")

    top_k = tuple(int(movie_id) for movie_id in ranked_movie_ids[:k])
    if len(top_k) != len(set(top_k)):
        raise ValueError("ranking contains duplicate movie IDs")
    hit_count = sum(movie_id in eligible_relevance for movie_id in top_k)
    dcg = sum(
        discounted_gain(eligible_relevance.get(movie_id, 0), rank)
        for rank, movie_id in enumerate(top_k, 1)
    )
    ideal = sorted(eligible_relevance.values(), reverse=True)[:k]
    idcg = sum(discounted_gain(value, rank) for rank, value in enumerate(ideal, 1))
    return UserMetrics(
        hit_rate_at_10=float(hit_count > 0),
        recall_at_10=hit_count / len(eligible_relevance),
        dcg_at_10=dcg,
        idcg_at_10=idcg,
        ndcg_at_10=dcg / idcg,
    )


def mean_metrics(rows: Iterable[UserMetrics]) -> dict[str, float]:
    values = tuple(rows)
    if not values:
        raise ValueError("at least one evaluable user is required")
    count = len(values)
    return {
        "ndcg_at_10": sum(row.ndcg_at_10 for row in values) / count,
        "recall_at_10": sum(row.recall_at_10 for row in values) / count,
        "hit_rate_at_10": sum(row.hit_rate_at_10 for row in values) / count,
    }
