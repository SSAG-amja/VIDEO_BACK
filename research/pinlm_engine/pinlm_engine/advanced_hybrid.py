from __future__ import annotations

import math

from dataclasses import asdict, dataclass

from typing import Mapping, Sequence

import numpy as np

from .types import TrainingInput

@dataclass(frozen=True, slots=True)
class TwoStageLightFMConfig:
    shortlist_size: int = 50
    ordering_weight: float = 0.20
    calibration: str = "rank_percentile"
    adaptive_routing: bool = False
    actor_confidence_gain: float = 0.05
    theme_confidence_gain: float = 0.20
    minimum_ordering_weight: float = 0.05
    maximum_ordering_weight: float = 0.45

    def as_dict(self) -> dict:
        return asdict(self)

@dataclass(frozen=True, slots=True)
class PairwiseOntologyConfig:
    shortlist_size: int = 30
    pairwise_advantage: float = 0.02
    medium_confidence: float = 0.45
    high_confidence: float = 0.65
    very_high_confidence: float = 0.82
    medium_max_move: int = 2
    high_max_move: int = 4
    very_high_max_move: int = 7
    margin_std_limit: float = 0.45
    top3_threshold: float = 0.86
    top5_threshold: float = 0.74
    top10_threshold: float = 0.48
    minimum_agreement: int = 2
    maximum_promotions: int = 4
    primary_weight: float = 0.42
    director_weight: float = 0.13
    genre_weight: float = 0.10
    support_weight: float = 0.05
    strong_profile_weight: float = 0.20
    broad_profile_weight: float = 0.10
    semantic_confidence_weight: float = 0.72
    lightfm_confidence_weight: float = 0.28

    def as_dict(self) -> dict:
        return asdict(self)

def two_stage_lightfm_ordering(
    retrieval: Sequence[tuple[int, float]],
    ordering: Sequence[tuple[int, float]],
    *,
    input_data: TrainingInput,
    feature_rows: Mapping[int, Mapping[str, float]],
    config: TwoStageLightFMConfig,
) -> tuple[list[tuple[int, float]], dict[str, object]]:
    """Use a semantic LightFM only to order a retrieval LightFM shortlist."""
    if not 0.0 <= config.ordering_weight <= 1.0:
        raise ValueError("ordering_weight must be in [0, 1]")
    shortlist = list(retrieval[: config.shortlist_size])
    ordering_scores = dict(ordering)
    ids = [movie_id for movie_id, _score in shortlist]
    missing = set(ids) - set(ordering_scores)
    if missing:
        raise ValueError(
            f"ordering LightFM did not score {len(missing)} retrieval-shortlist items"
        )
    retrieval_calibrated = _local_calibrate(dict(shortlist), ids, config.calibration)
    ordering_calibrated = _local_calibrate(ordering_scores, ids, config.calibration)
    actor_confidence = _history_family_confidence(input_data, feature_rows, "actor")
    theme_confidence = _history_family_confidence(input_data, feature_rows, "theme")
    weight = config.ordering_weight
    if config.adaptive_routing:
        weight += (
            config.actor_confidence_gain * actor_confidence
            + config.theme_confidence_gain * theme_confidence
        )
        weight = min(config.maximum_ordering_weight, max(config.minimum_ordering_weight, weight))
    fused = [
        (
            movie_id,
            (1.0 - weight) * retrieval_calibrated[movie_id]
            + weight * ordering_calibrated[movie_id],
        )
        for movie_id in ids
    ]
    fused.sort(key=lambda pair: (-pair[1], ids.index(pair[0]), pair[0]))
    selected = {movie_id for movie_id, _score in fused}
    tail = [pair for pair in retrieval if pair[0] not in selected]
    return fused + tail, {
        "ordering_weight": weight,
        "actor_confidence": actor_confidence,
        "theme_confidence": theme_confidence,
        "calibration": config.calibration,
    }

def build_strong_preference_profile(
    input_data: TrainingInput,
    feature_rows: Mapping[int, Mapping[str, float]],
    *,
    families: Sequence[str] = ("genre", "actor", "director", "theme", "keyword", "mood"),
) -> dict[str, dict[str, float]]:
    """Build broad(Pinned+Saved) and strong(Saved-heavy) profiles from TRAIN only."""
    selected = set(families)
    broad: dict[str, float] = {}
    strong: dict[str, float] = {}
    occurrence: dict[str, int] = {}
    saved_occurrence: dict[str, int] = {}
    for interaction in input_data.training_interactions:
        if interaction.rating < 3.5:
            continue
        for token, value in feature_rows.get(interaction.movie_id, {}).items():
            family = token.split(":", 1)[0]
            if family not in selected:
                continue
            broad[token] = broad.get(token, 0.0) + float(value) * (
                2.0 if interaction.rating == 5.0 else 1.0
            )
            occurrence[token] = occurrence.get(token, 0) + 1
            if interaction.rating == 5.0:
                strong[token] = strong.get(token, 0.0) + 2.0 * float(value)
                saved_occurrence[token] = saved_occurrence.get(token, 0) + 1
    # Director is a niche signal: it enters the strong profile only after a repeat.
    strong = {
        token: value
        for token, value in strong.items()
        if not token.startswith("director:") or saved_occurrence.get(token, 0) >= 2
    }
    return {
        "broad": _normalize_by_family(broad),
        "strong": _normalize_by_family(strong),
        "occurrence": {token: float(value) for token, value in occurrence.items()},
    }

def pairwise_ontology_rerank(
    ranking: Sequence[tuple[int, float]],
    evidence_by_movie: Mapping[int, Mapping[str, Mapping[str, float]]],
    feature_rows: Mapping[int, Mapping[str, float]],
    profile: Mapping[str, Mapping[str, float]],
    *,
    config: PairwiseOntologyConfig,
) -> tuple[list[tuple[int, float]], dict[int, dict[str, float]]]:
    """Local promotion-only swaps using CF margin and ontology/profile evidence."""
    pool = list(ranking[: config.shortlist_size])
    if len(pool) <= 5:
        return list(ranking), {}
    raw = np.asarray([score for _movie_id, score in pool], dtype=np.float64)
    std = max(float(raw.std()), 1e-12)
    base_rank = {movie_id: index for index, (movie_id, _score) in enumerate(pool, 1)}
    confidence: dict[int, float] = {}
    trace: dict[int, dict[str, float]] = {}
    for rank, (movie_id, score) in enumerate(pool, 1):
        family_support = _hierarchical_support(evidence_by_movie.get(movie_id, {}))
        broad_affinity = _profile_affinity(feature_rows.get(movie_id, {}), profile.get("broad", {}))
        strong_affinity = _profile_affinity(feature_rows.get(movie_id, {}), profile.get("strong", {}))
        agreeing = int(family_support["agreeing_families"])
        agreement_factor = (1.0, 1.0, 1.35, 1.70, 2.0)[min(agreeing, 4)]
        semantic = min(
            1.0,
            agreement_factor
            * (
                config.primary_weight * family_support["primary"]
                + config.director_weight * family_support["director"]
                + config.genre_weight * family_support["genre"]
                + config.support_weight * family_support["support"]
                + config.strong_profile_weight * strong_affinity
                + config.broad_profile_weight * broad_affinity
            ),
        )
        lightfm = max(0.0, min(1.0, 0.5 + (float(score) - float(raw[min(9, len(raw)-1)])) / (4.0 * std)))
        confidence_total = (
            config.semantic_confidence_weight + config.lightfm_confidence_weight
        )
        if confidence_total <= 0.0:
            raise ValueError("pairwise confidence weights must have positive total")
        confidence[movie_id] = (
            config.semantic_confidence_weight * semantic
            + config.lightfm_confidence_weight * lightfm
        ) / confidence_total
        trace[movie_id] = {
            "base_rank": rank,
            "raw_lightfm_score": float(score),
            "semantic_confidence": semantic,
            "lightfm_confidence": lightfm,
            "strong_positive_affinity": strong_affinity,
            "broad_positive_affinity": broad_affinity,
            **family_support,
            "pairwise_confidence": confidence[movie_id],
        }

    ordered = [movie_id for movie_id, _score in pool]
    score_by_id = dict(pool)
    promotions = 0
    # High-confidence candidates are considered first, but every swap is local.
    challengers = sorted(
        ordered[5:20], key=lambda movie_id: (-confidence[movie_id], base_rank[movie_id], movie_id)
    )
    for movie_id in challengers:
        if promotions >= config.maximum_promotions:
            break
        candidate_confidence = confidence[movie_id]
        if candidate_confidence < config.medium_confidence:
            continue
        max_move = (
            config.very_high_max_move
            if candidate_confidence >= config.very_high_confidence
            else config.high_max_move
            if candidate_confidence >= config.high_confidence
            else config.medium_max_move
        )
        start = ordered.index(movie_id)
        minimum_index = max(0, start - max_move)
        while ordered.index(movie_id) > minimum_index:
            index = ordered.index(movie_id)
            incumbent_id = ordered[index - 1]
            target_rank = index
            threshold = (
                config.top3_threshold
                if target_rank <= 3
                else config.top5_threshold
                if target_rank <= 5
                else config.top10_threshold
            )
            gap = max(0.0, score_by_id[incumbent_id] - score_by_id[movie_id]) / std
            advantage = candidate_confidence - confidence[incumbent_id]
            agreeing = int(trace[movie_id]["agreeing_families"])
            if (
                candidate_confidence < threshold
                or agreeing < config.minimum_agreement
                or gap > config.margin_std_limit
                or advantage < config.pairwise_advantage
            ):
                break
            ordered[index - 1], ordered[index] = ordered[index], ordered[index - 1]
            promotions += 1
            trace[movie_id]["swaps"] = int(trace[movie_id].get("swaps", 0)) + 1
            trace[movie_id]["last_swapped_incumbent"] = incumbent_id
            if promotions >= config.maximum_promotions:
                break
    pool_ids = set(ordered)
    final = [(movie_id, score_by_id[movie_id]) for movie_id in ordered]
    final.extend(pair for pair in ranking if pair[0] not in pool_ids)
    for rank, (movie_id, _score) in enumerate(final[: config.shortlist_size], 1):
        trace[movie_id]["final_rank"] = rank
    return final, trace

def _local_calibrate(
    scores: Mapping[int, float], order: Sequence[int], method: str
) -> dict[int, float]:
    values = np.asarray([scores[movie_id] for movie_id in order], dtype=np.float64)
    if method == "rank_percentile":
        ranked = sorted(order, key=lambda movie_id: (-scores[movie_id], movie_id))
        ranks = {movie_id: index for index, movie_id in enumerate(ranked)}
        calibrated = np.asarray(
            [1.0 - ranks[movie_id] / max(1, len(order) - 1) for movie_id in order]
        )
    elif method == "zscore":
        calibrated = (values - float(values.mean())) / max(float(values.std()), 1e-12)
    elif method == "robust_zscore":
        median = float(np.median(values))
        mad = float(np.median(np.abs(values - median)))
        calibrated = (values - median) / max(1.4826 * mad, 1e-12)
    elif method == "local_minmax":
        calibrated = (values - float(values.min())) / max(
            float(values.max() - values.min()), 1e-12
        )
    elif method == "margin_rank10":
        rank10 = sorted(values, reverse=True)[min(9, len(values) - 1)]
        calibrated = (values - rank10) / max(float(values.std()), 1e-12)
    else:
        raise ValueError(f"unknown local calibration: {method}")
    return {movie_id: float(calibrated[index]) for index, movie_id in enumerate(order)}

def _normalize_by_family(values: Mapping[str, float]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for token, value in values.items():
        family = token.split(":", 1)[0]
        totals[family] = totals.get(family, 0.0) + max(0.0, float(value))
    return {
        token: max(0.0, float(value)) / max(totals[token.split(":", 1)[0]], 1e-12)
        for token, value in values.items()
    }

def _profile_affinity(
    movie_features: Mapping[str, float], profile: Mapping[str, float]
) -> float:
    by_family: dict[str, list[float]] = {}
    for token, value in movie_features.items():
        if token in profile and value > 0:
            by_family.setdefault(token.split(":", 1)[0], []).append(float(profile[token]))
    if not by_family:
        return 0.0
    family_scores = [sum(values) / len(values) for values in by_family.values()]
    return min(1.0, sum(family_scores) / len(family_scores))

def _hierarchical_support(
    evidence: Mapping[str, Mapping[str, float]],
) -> dict[str, float]:
    def value(family: str) -> tuple[float, int]:
        item = evidence.get(family, {})
        score = max(0.0, float(item.get("positive", 0.0)))
        matches = max(0, int(item.get("positive_matches", 0)))
        return score / (1.0 + score), matches

    actor, actor_matches = value("actor")
    theme, theme_matches = value("theme")
    director, director_matches = value("director")
    genre, genre_matches = value("genre")
    keyword, keyword_matches = value("keyword")
    mood, mood_matches = value("mood")
    primary = 0.5 * actor + 0.5 * theme
    support = (0.5 * keyword + 0.5 * mood) if (actor_matches or theme_matches) else 0.0
    agreeing = sum(
        matches > 0
        for matches in (
            actor_matches,
            theme_matches,
            director_matches,
            genre_matches,
            keyword_matches,
            mood_matches,
        )
    )
    return {
        "primary": primary,
        "director": director if director_matches >= 2 else 0.0,
        "genre": genre,
        "support": support,
        "agreeing_families": float(agreeing),
    }

def _history_family_confidence(
    input_data: TrainingInput,
    feature_rows: Mapping[int, Mapping[str, float]],
    family: str,
) -> float:
    positives = [row for row in input_data.training_interactions if row.rating >= 3.5]
    if not positives:
        return 0.0
    occurrences: dict[str, float] = {}
    saved_occurrences: dict[str, int] = {}
    covered = 0
    for interaction in positives:
        tokens = [
            token
            for token in feature_rows.get(interaction.movie_id, {})
            if token.split(":", 1)[0] == family
        ]
        if tokens:
            covered += 1
        for token in tokens:
            occurrences[token] = occurrences.get(token, 0.0) + (
                2.0 if interaction.rating == 5.0 else 1.0
            )
            if interaction.rating == 5.0:
                saved_occurrences[token] = saved_occurrences.get(token, 0) + 1
    if not occurrences:
        return 0.0
    total = sum(occurrences.values())
    recurrence = sum(max(0.0, value - 1.0) for value in occurrences.values()) / max(total, 1e-12)
    concentration = sum(sorted(occurrences.values(), reverse=True)[:3]) / max(total, 1e-12)
    repeated_saved = sum(value >= 2 for value in saved_occurrences.values())
    saved_signal = min(1.0, repeated_saved / 3.0)
    coverage = covered / len(positives)
    return max(
        0.0,
        min(1.0, coverage * (0.50 * recurrence + 0.30 * concentration + 0.20 * saved_signal)),
    )
