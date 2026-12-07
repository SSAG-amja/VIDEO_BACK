from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence


@dataclass(frozen=True, slots=True)
class SafeRerankConfig:
    shortlist_size: int = 50
    enabled_families: tuple[str, ...] = (
        "genre",
        "actor",
        "director",
        "keyword",
        "mood",
        "theme",
    )
    positive_weight: float = 0.04
    negative_weight: float = 0.015
    promotion_cap: float = 0.05
    demotion_cap: float = 0.015
    confidence_pairs: int = 4
    negative_confidence_pairs: int = 8
    top5_demotion_scale: float = 0.15
    top10_demotion_scale: float = 0.40
    max_top5_drop: int = 2
    max_top10_drop: int = 4

    def as_dict(self) -> dict:
        return asdict(self)


def safe_rerank(
    lightfm_ranking: Sequence[tuple[int, float]],
    evidence_by_movie: Mapping[int, Mapping[str, Mapping[str, float]]],
    *,
    config: SafeRerankConfig,
) -> tuple[list[tuple[int, float]], dict[int, dict[str, float]]]:
    """Apply confidence-gated, bounded residuals while protecting top ranks."""
    shortlist = list(lightfm_ranking[: config.shortlist_size])
    if not shortlist:
        return list(lightfm_ranking), {}
    size = len(shortlist)
    family_set = set(config.enabled_families)
    raw_positive: dict[int, float] = {}
    raw_negative: dict[int, float] = {}
    pair_positive: dict[int, int] = {}
    pair_negative: dict[int, int] = {}
    covered: dict[int, int] = {}
    for movie_id, _score in shortlist:
        families = evidence_by_movie.get(movie_id, {})
        selected = [value for key, value in families.items() if key in family_set]
        raw_positive[movie_id] = sum(float(value.get("positive", 0.0)) for value in selected)
        raw_negative[movie_id] = sum(float(value.get("negative", 0.0)) for value in selected)
        pair_positive[movie_id] = sum(int(value.get("positive_matches", 0)) for value in selected)
        pair_negative[movie_id] = sum(int(value.get("negative_matches", 0)) for value in selected)
        covered[movie_id] = sum(
            bool(value.get("positive", 0.0) or value.get("negative", 0.0))
            for value in selected
        )
    positive_scale = max(raw_positive.values(), default=0.0)
    negative_scale = max(raw_negative.values(), default=0.0)
    traces: dict[int, dict[str, float]] = {}
    rescored = []
    for base_rank, (movie_id, raw_score) in enumerate(shortlist, 1):
        base = 1.0 - (base_rank - 1) / max(1, size - 1)
        coverage = covered[movie_id] / max(1, len(family_set))
        positive_confidence = min(1.0, pair_positive[movie_id] / config.confidence_pairs)
        positive_confidence *= math.sqrt(coverage)
        negative_confidence = min(
            1.0, pair_negative[movie_id] / config.negative_confidence_pairs
        )
        negative_confidence *= math.sqrt(coverage)
        promotion = (
            config.positive_weight
            * (raw_positive[movie_id] / positive_scale if positive_scale else 0.0)
            * positive_confidence
        )
        demotion = (
            config.negative_weight
            * (raw_negative[movie_id] / negative_scale if negative_scale else 0.0)
            * negative_confidence
        )
        promotion = min(config.promotion_cap, promotion)
        demotion = min(config.demotion_cap, demotion)
        if base_rank <= 5:
            demotion *= config.top5_demotion_scale
        elif base_rank <= 10:
            demotion *= config.top10_demotion_scale
        correction = promotion - demotion
        final = base + correction
        traces[movie_id] = {
            "base_rank": base_rank,
            "raw_lightfm_score": float(raw_score),
            "calibrated_base_score": base,
            "positive_signal": raw_positive[movie_id],
            "negative_signal": raw_negative[movie_id],
            "positive_confidence": positive_confidence,
            "negative_confidence": negative_confidence,
            "promotion": promotion,
            "demotion": demotion,
            "correction": correction,
            "unprotected_final_score": final,
        }
        rescored.append((movie_id, final, base_rank))
    rescored.sort(key=lambda item: (-item[1], item[2], item[0]))
    ordered_ids = _protect_ranks(
        rescored,
        base_ids=[movie_id for movie_id, _score in shortlist],
        config=config,
    )
    final_score = {movie_id: score for movie_id, score, _rank in rescored}
    head = [(movie_id, final_score[movie_id]) for movie_id in ordered_ids]
    head_ids = set(ordered_ids)
    tail = [item for item in lightfm_ranking if item[0] not in head_ids]
    for rank, (movie_id, _score) in enumerate(head, 1):
        traces[movie_id]["final_rank"] = rank
        traces[movie_id]["final_score"] = final_score[movie_id]
    return head + tail, traces


def _protect_ranks(
    rescored: Sequence[tuple[int, float, int]],
    *,
    base_ids: Sequence[int],
    config: SafeRerankConfig,
) -> list[int]:
    remaining = [movie_id for movie_id, _score, _rank in rescored]
    result: list[int] = []
    for position in range(1, len(base_ids) + 1):
        forced = []
        for movie_id in remaining:
            base_rank = base_ids.index(movie_id) + 1
            max_drop = (
                config.max_top5_drop
                if base_rank <= 5
                else config.max_top10_drop if base_rank <= 10 else len(base_ids)
            )
            if position >= base_rank + max_drop:
                forced.append((base_rank, movie_id))
        chosen = min(forced)[1] if forced else remaining[0]
        result.append(chosen)
        remaining.remove(chosen)
    return result
