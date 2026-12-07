from __future__ import annotations

from typing import Callable

from pinlm_engine.ontology.domain.schemas import FeatureDirection

from pinlm_engine.ontology.domain.feature_registry import FeatureName

from typing import Iterable

from pinlm_engine.ontology.domain.schemas import LongTermProfile

from pinlm_engine.ontology.domain.schemas import OnboardingProfile

from pinlm_engine.ontology.domain.schemas import OttFilterMode

from pinlm_engine.ontology.config import PREFERENCE_SHIFT_DISTANCE_NOISE_FLOOR

from pinlm_engine.ontology.config import PREFERENCE_SHIFT_DRIFT_DISTANCE_THRESHOLD

from pinlm_engine.ontology.config import PREFERENCE_SHIFT_MIN_HISTORICAL_MOVIES

from pinlm_engine.ontology.config import PREFERENCE_SHIFT_PRIMARY_FAMILY_WEIGHTS

from pinlm_engine.ontology.config import PREFERENCE_SHIFT_PRIMARY_GROUP_WEIGHT

from pinlm_engine.ontology.config import PREFERENCE_SHIFT_SECONDARY_FAMILY_WEIGHTS

from pinlm_engine.ontology.config import PREFERENCE_SHIFT_SECONDARY_ONLY_CAP

from pinlm_engine.ontology.config import PROFILE_ACTION_STRENGTHS

from pinlm_engine.ontology.config import PROFILE_EVIDENCE_PER_FEATURE

from pinlm_engine.ontology.config import PROFILE_FEATURE_SCORE_CAPS

from pinlm_engine.ontology.config import PROFILE_FEATURE_TOP_K

from pinlm_engine.ontology.domain.schemas import ProfileFamilyDiagnostics

from pinlm_engine.ontology.domain.schemas import ProfileFeatureEvidence

from pinlm_engine.ontology.domain.schemas import ProfileFeatureSignal

from pinlm_engine.ontology.domain.schemas import ProfileMaturity

from pinlm_engine.ontology.domain.schemas import RuntimeProfileBuildResult

from pinlm_engine.ontology.domain.schemas import RuntimeProfileDiagnostics

from pinlm_engine.ontology.config import SHORT_TERM_FEATURE_TOP_K

from pinlm_engine.ontology.config import SHORT_TERM_HALF_LIFE_DAYS

from pinlm_engine.ontology.config import SHORT_TERM_MAX_ACTIONS

from pinlm_engine.ontology.config import SHORT_TERM_MIN_DISTINCT_POSITIVE_MOVIES

from pinlm_engine.ontology.config import SHORT_TERM_STRONG_MIN_DISTINCT_MOVIES

from pinlm_engine.ontology.config import SHORT_TERM_STRONG_MIN_WEIGHT

from pinlm_engine.ontology.config import SHORT_TERM_WINDOW_DAYS

from pinlm_engine.ontology.domain.schemas import ServingContext

from pinlm_engine.ontology.domain.schemas import ShortTermPreferenceState

from pinlm_engine.ontology.domain.schemas import ShortTermProfile

from pinlm_engine.ontology.domain.behavior import SnapshotAction

from pinlm_engine.ontology.domain.behavior import SnapshotSignal

from pinlm_engine.ontology.domain.schemas import UserProfileBundle

from dataclasses import dataclass

from datetime import datetime

from collections import defaultdict

from dataclasses import field

import math

from pinlm_engine.ontology.domain.behavior import normalize_datetime

from pinlm_engine.ontology.domain.behavior import recency_multiplier

from dataclasses import replace

from pinlm_engine.ontology.domain.behavior import signal_sort_key

from datetime import timedelta

PROFILE_FEATURE_ORDER = (
    FeatureName.GENRE,
    FeatureName.KEYWORD,
    FeatureName.ACTOR,
    FeatureName.DIRECTOR,
    FeatureName.THEME,
    FeatureName.MOOD,
)

RELATION_FEATURES = {
    "has_genre": FeatureName.GENRE,
    "has_keyword": FeatureName.KEYWORD,
    "has_actor": FeatureName.ACTOR,
    "has_director": FeatureName.DIRECTOR,
    "has_theme": FeatureName.THEME,
    "has_mood": FeatureName.MOOD,
}

POSITIVE_PROFILE_ACTIONS = frozenset(
    {
        SnapshotAction.FAVORITE,
        SnapshotAction.WATCHED,
        SnapshotAction.SAVED,
        SnapshotAction.PINNED,
    }
)

SHORT_TERM_ACTIONS = frozenset(
    {
        SnapshotAction.WATCHED,
        SnapshotAction.SAVED,
        SnapshotAction.PINNED,
        SnapshotAction.PASSED,
    }
)

@dataclass(frozen=True, slots=True)
class GraphProfileEdge:
    ontology_build_id: int
    edge_id: int
    movie_id: int
    relation_type: str
    feature: FeatureName
    ref_id: str
    edge_strength: float
    family_size: int

    def __post_init__(self) -> None:
        if self.ontology_build_id <= 0 or self.edge_id <= 0 or self.movie_id <= 0:
            raise ValueError("graph profile edge IDs must be positive")
        if self.relation_type not in RELATION_FEATURES:
            raise ValueError("graph profile edge relation is not profile-enabled")
        if RELATION_FEATURES[self.relation_type] != self.feature:
            raise ValueError("graph profile edge relation/feature mismatch")
        if not self.ref_id.strip():
            raise ValueError("graph profile edge ref_id cannot be empty")
        if not math.isfinite(self.edge_strength) or not 0.0 <= self.edge_strength <= 1.0:
            raise ValueError("graph profile edge strength must be between 0 and 1")
        if self.family_size <= 0:
            raise ValueError("graph profile edge family size must be positive")

@dataclass(frozen=True, slots=True)
class PreferenceShiftAssessment:
    state: ShortTermPreferenceState
    recent_evidence_confidence: float
    semantic_distance: float
    drift_confidence: float
    components: dict[str, float]

@dataclass(slots=True)
class _FeatureAccumulator:
    raw_score: float = 0.0
    contribution_count: int = 0
    latest_at: datetime | None = None
    actions: set[str] = field(default_factory=set)
    evidence: list[ProfileFeatureEvidence] = field(default_factory=list)

def assemble_user_runtime_profile(
    *,
    user_id: int,
    ontology_build_id: int,
    as_of: datetime,
    signals: Iterable[SnapshotSignal],
    onboarding_genre_ids: frozenset[int],
    subscribed_ott_ids: frozenset[int],
    edges_by_movie: dict[int, tuple[GraphProfileEdge, ...]],
    model_user_known: bool,
    ott_mode: OttFilterMode,
) -> RuntimeProfileBuildResult:
    cutoff_at = normalize_datetime(as_of)
    sorted_signals = tuple(sorted(signals, key=signal_sort_key))
    if any(signal.user_id != user_id for signal in sorted_signals):
        raise ValueError("runtime profile signals contain a mismatched user ID")
    positive_signals, negative_signals = resolve_directional_signals(sorted_signals)
    watched_movie_ids = frozenset(
        signal.movie_id
        for signal in sorted_signals
        if signal.action == SnapshotAction.WATCHED
    )
    positive_movie_ids = frozenset(signal.movie_id for signal in positive_signals)
    negative_movie_ids = frozenset(signal.movie_id for signal in negative_signals)
    excluded_movie_ids = watched_movie_ids | negative_movie_ids

    long_positive, long_positive_diagnostics = aggregate_profile_features(
        positive_signals,
        edges_by_movie=edges_by_movie,
        ontology_build_id=ontology_build_id,
        direction=FeatureDirection.POSITIVE,
        as_of=cutoff_at,
        decay=long_term_decay,
        top_k=PROFILE_FEATURE_TOP_K,
    )
    long_negative, long_negative_diagnostics = aggregate_profile_features(
        negative_signals,
        edges_by_movie=edges_by_movie,
        ontology_build_id=ontology_build_id,
        direction=FeatureDirection.NEGATIVE,
        as_of=cutoff_at,
        decay=long_term_decay,
        top_k=PROFILE_FEATURE_TOP_K,
    )

    short_signals = select_short_term_signals(sorted_signals, as_of=cutoff_at)
    short_positive_signals, short_negative_signals = resolve_directional_signals(short_signals)
    short_positive, short_positive_diagnostics = aggregate_profile_features(
        short_positive_signals,
        edges_by_movie=edges_by_movie,
        ontology_build_id=ontology_build_id,
        direction=FeatureDirection.POSITIVE,
        as_of=cutoff_at,
        decay=short_term_decay,
        top_k=SHORT_TERM_FEATURE_TOP_K,
    )
    short_negative, short_negative_diagnostics = aggregate_profile_features(
        short_negative_signals,
        edges_by_movie=edges_by_movie,
        ontology_build_id=ontology_build_id,
        direction=FeatureDirection.NEGATIVE,
        as_of=cutoff_at,
        decay=short_term_decay,
        top_k=SHORT_TERM_FEATURE_TOP_K,
    )
    historical_positive_signals = tuple(
        signal
        for signal in positive_signals
        if signal not in short_positive_signals
    )
    historical_positive, _ = aggregate_profile_features(
        historical_positive_signals,
        edges_by_movie=edges_by_movie,
        ontology_build_id=ontology_build_id,
        direction=FeatureDirection.POSITIVE,
        as_of=cutoff_at,
        decay=long_term_decay,
        top_k=PROFILE_FEATURE_TOP_K,
    )
    recent_positive_movie_weights = positive_movie_weights(short_positive_signals)
    shift_assessment = assess_preference_shift(
        recent_positive=short_positive,
        historical_positive=historical_positive,
        recent_positive_movie_count=len(recent_positive_movie_weights),
        recent_positive_weight_sum=sum(recent_positive_movie_weights.values()),
        historical_positive_movie_count=len(
            {signal.movie_id for signal in historical_positive_signals}
        ),
        recent_negative_action_count=len(short_negative_signals),
    )

    favorite_movie_ids = frozenset(
        signal.movie_id
        for signal in sorted_signals
        if signal.action == SnapshotAction.FAVORITE
        and signal.movie_id not in negative_movie_ids
    )
    favorite_signals = tuple(
        signal
        for signal in positive_signals
        if signal.action == SnapshotAction.FAVORITE
    )
    onboarding_priors, _ = aggregate_profile_features(
        favorite_signals,
        edges_by_movie=edges_by_movie,
        ontology_build_id=ontology_build_id,
        direction=FeatureDirection.POSITIVE,
        as_of=cutoff_at,
        decay=long_term_decay,
        top_k=PROFILE_FEATURE_TOP_K,
    )

    onboarding = OnboardingProfile(
        user_id=user_id,
        favorite_movie_ids=favorite_movie_ids,
        genre_ids=onboarding_genre_ids,
        derived_feature_priors=onboarding_priors,
    )
    long_term = LongTermProfile(
        user_id=user_id,
        as_of=cutoff_at,
        maturity=profile_maturity(
            positive_pair_count=len(positive_movie_ids),
            has_onboarding=bool(favorite_movie_ids or onboarding_genre_ids),
        ),
        model_user_known=model_user_known,
        positive_movie_ids=positive_movie_ids,
        negative_movie_ids=negative_movie_ids,
        excluded_movie_ids=excluded_movie_ids,
        positive_features=long_positive,
        negative_features=long_negative,
        positive_pair_count=len(positive_movie_ids),
        passed_pair_count=len(negative_movie_ids),
        watched_pair_count=len(watched_movie_ids),
    )
    short_term = ShortTermProfile(
        user_id=user_id,
        as_of=cutoff_at,
        window_action_count=len(short_positive_signals) + len(short_negative_signals),
        drift_confidence=shift_assessment.drift_confidence,
        preference_state=shift_assessment.state,
        recent_evidence_confidence=shift_assessment.recent_evidence_confidence,
        semantic_distance=shift_assessment.semantic_distance,
        recent_positive_movie_ids=frozenset(
            signal.movie_id for signal in short_positive_signals
        ),
        recent_negative_movie_ids=frozenset(
            signal.movie_id for signal in short_negative_signals
        ),
        positive_features=short_positive,
        negative_features=short_negative,
    )
    serving_context = ServingContext(
        user_id=user_id,
        ott_mode=ott_mode,
        availability_as_of=cutoff_at,
        subscribed_ott_ids=subscribed_ott_ids,
    )
    graph_movie_ids = frozenset(edges_by_movie)
    feature_uncovered_movie_ids = tuple(
        sorted((positive_movie_ids | negative_movie_ids) - graph_movie_ids)
    )
    bundle = UserProfileBundle(
        user_id=user_id,
        onboarding=onboarding,
        long_term=long_term,
        short_term=short_term,
        serving_context=serving_context,
    )
    diagnostics = RuntimeProfileDiagnostics(
        ontology_build_id=ontology_build_id,
        elapsed_seconds=0.0,
        source_action_count=len(sorted_signals),
        graph_source_movie_count=len(positive_movie_ids | negative_movie_ids),
        graph_covered_movie_count=len((positive_movie_ids | negative_movie_ids) & graph_movie_ids),
        feature_uncovered_movie_ids=feature_uncovered_movie_ids,
        long_term_families=long_positive_diagnostics + long_negative_diagnostics,
        short_term_families=short_positive_diagnostics + short_negative_diagnostics,
        drift_components=shift_assessment.components,
    )
    return RuntimeProfileBuildResult(bundle=bundle, diagnostics=diagnostics)

def build_onboarding_feature_signals(
    onboarding: OnboardingProfile,
) -> tuple[ProfileFeatureSignal, ...]:
    signals = {
        (signal.feature, signal.ref_id): signal
        for signal in onboarding.derived_feature_priors
    }
    for genre_id in onboarding.genre_ids:
        key = (FeatureName.GENRE, str(genre_id))
        existing = signals.get(key)
        if existing is None:
            signals[key] = ProfileFeatureSignal(
                feature=FeatureName.GENRE,
                ref_id=str(genre_id),
                direction=FeatureDirection.POSITIVE,
                score=1.0,
                raw_score=1.0,
            )
            continue
        if existing.score < 1.0:
            signals[key] = replace(
                existing,
                score=1.0,
                raw_score=max(existing.raw_score or existing.score, 1.0),
            )
    return tuple(
        signals[key]
        for key in sorted(signals, key=lambda item: (item[0].value, item[1]))
    )

def aggregate_profile_features(
    signals: Iterable[SnapshotSignal],
    *,
    edges_by_movie: dict[int, tuple[GraphProfileEdge, ...]],
    ontology_build_id: int,
    direction: FeatureDirection,
    as_of: datetime,
    decay: Callable[[SnapshotSignal, datetime], float],
    top_k: dict[str, int],
) -> tuple[tuple[ProfileFeatureSignal, ...], tuple[ProfileFamilyDiagnostics, ...]]:
    accumulators: dict[tuple[FeatureName, str], _FeatureAccumulator] = defaultdict(
        _FeatureAccumulator
    )
    for signal in signals:
        if direction == FeatureDirection.POSITIVE and signal.action not in POSITIVE_PROFILE_ACTIONS:
            raise ValueError("positive profile aggregation received a non-positive action")
        if direction == FeatureDirection.NEGATIVE and signal.action != SnapshotAction.PASSED:
            raise ValueError("negative profile aggregation requires passed actions")
        action_strength = PROFILE_ACTION_STRENGTHS[signal.action.value]
        recency = decay(signal, as_of)
        for edge in edges_by_movie.get(signal.movie_id, ()):
            if edge.ontology_build_id != ontology_build_id:
                raise ValueError("profile edge belongs to a different ontology build")
            if edge.movie_id != signal.movie_id:
                raise ValueError("profile edge is indexed under a different movie")
            normalizer = 1.0 / math.sqrt(edge.family_size)
            contribution = action_strength * recency * edge.edge_strength * normalizer
            if contribution <= 0:
                continue
            evidence = ProfileFeatureEvidence(
                ontology_build_id=ontology_build_id,
                edge_id=edge.edge_id,
                relation_type=edge.relation_type,
                source_movie_id=signal.movie_id,
                action=signal.action.value,
                direction=direction,
                occurred_at=signal.occurred_at,
                action_strength=round(action_strength, 8),
                recency_multiplier=round(recency, 8),
                edge_strength=round(edge.edge_strength, 8),
                family_normalizer=round(normalizer, 8),
                contribution=round(contribution, 8),
            )
            accumulator = accumulators[(edge.feature, edge.ref_id)]
            accumulator.raw_score += contribution
            accumulator.contribution_count += 1
            accumulator.actions.add(signal.action.value)
            if signal.occurred_at is not None and (
                accumulator.latest_at is None or signal.occurred_at > accumulator.latest_at
            ):
                accumulator.latest_at = signal.occurred_at
            accumulator.evidence.append(evidence)
            accumulator.evidence.sort(
                key=lambda item: (-item.contribution, item.source_movie_id, item.edge_id)
            )
            del accumulator.evidence[PROFILE_EVIDENCE_PER_FEATURE:]

    output: list[ProfileFeatureSignal] = []
    diagnostics: list[ProfileFamilyDiagnostics] = []
    for feature in PROFILE_FEATURE_ORDER:
        family_values = [
            (ref_id, accumulator)
            for (item_feature, ref_id), accumulator in accumulators.items()
            if item_feature == feature
        ]
        family_values.sort(
            key=lambda item: (-item[1].raw_score, ref_id_sort_key(item[0]))
        )
        family_top_k = top_k[feature.value]
        retained = family_values[:family_top_k]
        score_cap = PROFILE_FEATURE_SCORE_CAPS[feature.value]
        for ref_id, accumulator in retained:
            evidence = tuple(accumulator.evidence)
            output.append(
                ProfileFeatureSignal(
                    feature=feature,
                    ref_id=ref_id,
                    direction=direction,
                    score=round(min(accumulator.raw_score, score_cap), 8),
                    raw_score=round(accumulator.raw_score, 8),
                    contribution_count=accumulator.contribution_count,
                    source_movie_ids=frozenset(item.source_movie_id for item in evidence),
                    source_actions=tuple(sorted(accumulator.actions)),
                    latest_at=accumulator.latest_at,
                    evidence=evidence,
                )
            )
        diagnostics.append(
            ProfileFamilyDiagnostics(
                feature=feature,
                direction=direction,
                source_edge_count=sum(item.contribution_count for _, item in family_values),
                source_value_count=len(family_values),
                retained_value_count=len(retained),
                dropped_value_count=len(family_values) - len(retained),
                top_k=family_top_k,
                score_cap=score_cap,
            )
        )
    return tuple(output), tuple(diagnostics)

def resolve_directional_signals(
    signals: Iterable[SnapshotSignal],
) -> tuple[tuple[SnapshotSignal, ...], tuple[SnapshotSignal, ...]]:
    by_movie: dict[int, list[SnapshotSignal]] = defaultdict(list)
    for signal in signals:
        by_movie[signal.movie_id].append(signal)
    positive: list[SnapshotSignal] = []
    negative: list[SnapshotSignal] = []
    for movie_id in sorted(by_movie):
        movie_signals = by_movie[movie_id]
        passed = [item for item in movie_signals if item.action == SnapshotAction.PASSED]
        if passed:
            negative.extend(passed)
            continue
        positive.extend(item for item in movie_signals if item.action in POSITIVE_PROFILE_ACTIONS)
    return (
        tuple(sorted(positive, key=signal_sort_key)),
        tuple(sorted(negative, key=signal_sort_key)),
    )

def select_short_term_signals(
    signals: Iterable[SnapshotSignal],
    *,
    as_of: datetime,
) -> tuple[SnapshotSignal, ...]:
    cutoff_at = normalize_datetime(as_of)
    oldest_at = cutoff_at - timedelta(days=SHORT_TERM_WINDOW_DAYS)
    eligible = [
        signal
        for signal in signals
        if signal.action in SHORT_TERM_ACTIONS
        and signal.occurred_at is not None
        and oldest_at <= normalize_datetime(signal.occurred_at) <= cutoff_at
    ]
    eligible.sort(
        key=lambda item: (
            normalize_datetime(item.occurred_at),
            item.movie_id,
            item.action.value,
        ),
        reverse=True,
    )
    return tuple(eligible[:SHORT_TERM_MAX_ACTIONS])

def assess_preference_shift(
    *,
    recent_positive: tuple[ProfileFeatureSignal, ...],
    historical_positive: tuple[ProfileFeatureSignal, ...],
    recent_positive_movie_count: int,
    recent_positive_weight_sum: float,
    historical_positive_movie_count: int,
    recent_negative_action_count: int,
) -> PreferenceShiftAssessment:
    if recent_positive_movie_count < 0 or historical_positive_movie_count < 0:
        raise ValueError("preference-shift movie counts cannot be negative")
    if not math.isfinite(recent_positive_weight_sum) or recent_positive_weight_sum < 0:
        raise ValueError("recent positive weight must be finite and non-negative")
    if recent_negative_action_count < 0:
        raise ValueError("recent negative action count cannot be negative")

    count_support = min(
        1.0,
        recent_positive_movie_count / SHORT_TERM_MIN_DISTINCT_POSITIVE_MOVIES,
    )
    strong_support = (
        min(1.0, recent_positive_weight_sum / SHORT_TERM_STRONG_MIN_WEIGHT)
        if recent_positive_movie_count >= SHORT_TERM_STRONG_MIN_DISTINCT_MOVIES
        else 0.0
    )
    evidence_confidence = max(count_support, strong_support)
    evidence_ready = (
        recent_positive_movie_count >= SHORT_TERM_MIN_DISTINCT_POSITIVE_MOVIES
        or (
            recent_positive_movie_count >= SHORT_TERM_STRONG_MIN_DISTINCT_MOVIES
            and recent_positive_weight_sum >= SHORT_TERM_STRONG_MIN_WEIGHT
        )
    )

    family_distances = {
        feature: feature_distribution_distance(
            recent_positive,
            historical_positive,
            feature=feature,
        )
        for feature in PROFILE_FEATURE_ORDER
    }
    primary_distance, primary_count = weighted_group_distance(
        family_distances,
        PREFERENCE_SHIFT_PRIMARY_FAMILY_WEIGHTS,
    )
    secondary_distance, secondary_count = weighted_group_distance(
        family_distances,
        PREFERENCE_SHIFT_SECONDARY_FAMILY_WEIGHTS,
    )
    if primary_count:
        if secondary_count:
            semantic_distance = (
                PREFERENCE_SHIFT_PRIMARY_GROUP_WEIGHT * primary_distance
                + (1.0 - PREFERENCE_SHIFT_PRIMARY_GROUP_WEIGHT) * secondary_distance
            )
        else:
            semantic_distance = primary_distance
    elif secondary_count:
        semantic_distance = min(
            PREFERENCE_SHIFT_SECONDARY_ONLY_CAP,
            secondary_distance * PREFERENCE_SHIFT_SECONDARY_ONLY_CAP,
        )
    else:
        semantic_distance = 0.0

    history_ready = historical_positive_movie_count >= PREFERENCE_SHIFT_MIN_HISTORICAL_MOVIES
    if not evidence_ready:
        state = ShortTermPreferenceState.INACTIVE
        drift_confidence = 0.0
    elif not history_ready or not primary_count:
        state = ShortTermPreferenceState.RECENT_INTEREST
        drift_confidence = 0.0
    else:
        calibrated_distance = max(
            0.0,
            (semantic_distance - PREFERENCE_SHIFT_DISTANCE_NOISE_FLOOR)
            / (1.0 - PREFERENCE_SHIFT_DISTANCE_NOISE_FLOOR),
        )
        drift_confidence = min(1.0, evidence_confidence * calibrated_distance)
        state = (
            ShortTermPreferenceState.DRIFT
            if semantic_distance >= PREFERENCE_SHIFT_DRIFT_DISTANCE_THRESHOLD
            else ShortTermPreferenceState.STABLE
        )

    components = {
        "recent_evidence_confidence": round(evidence_confidence, 8),
        "recent_positive_movie_count": float(recent_positive_movie_count),
        "recent_positive_weight_sum": round(recent_positive_weight_sum, 8),
        "recent_negative_action_count": float(recent_negative_action_count),
        "historical_positive_movie_count": float(historical_positive_movie_count),
        "primary_semantic_distance": round(primary_distance, 8),
        "secondary_semantic_distance": round(secondary_distance, 8),
        "semantic_distance": round(semantic_distance, 8),
        "distance_noise_floor": PREFERENCE_SHIFT_DISTANCE_NOISE_FLOOR,
        "comparable_primary_family_count": float(primary_count),
        "comparable_secondary_family_count": float(secondary_count),
        "drift_distance_threshold": PREFERENCE_SHIFT_DRIFT_DISTANCE_THRESHOLD,
    }
    for feature, distance in family_distances.items():
        if distance is not None:
            components[f"{feature.value}_distance"] = round(distance, 8)
    return PreferenceShiftAssessment(
        state=state,
        recent_evidence_confidence=round(evidence_confidence, 8),
        semantic_distance=round(semantic_distance, 8),
        drift_confidence=round(drift_confidence, 8),
        components=components,
    )

def positive_movie_weights(signals: Iterable[SnapshotSignal]) -> dict[int, float]:
    weights: dict[int, float] = {}
    for signal in signals:
        if signal.action not in POSITIVE_PROFILE_ACTIONS:
            continue
        weights[signal.movie_id] = max(
            weights.get(signal.movie_id, 0.0),
            PROFILE_ACTION_STRENGTHS[signal.action.value],
        )
    return weights

def feature_distribution_distance(
    recent: tuple[ProfileFeatureSignal, ...],
    historical: tuple[ProfileFeatureSignal, ...],
    *,
    feature: FeatureName,
) -> float | None:
    recent_scores = {
        item.ref_id: item.score for item in recent if item.feature == feature and item.score > 0
    }
    historical_scores = {
        item.ref_id: item.score
        for item in historical
        if item.feature == feature and item.score > 0
    }
    if not recent_scores or not historical_scores:
        return None
    recent_total = sum(recent_scores.values())
    historical_total = sum(historical_scores.values())
    refs = set(recent_scores) | set(historical_scores)
    overlap = sum(
        min(
            recent_scores.get(ref_id, 0.0) / recent_total,
            historical_scores.get(ref_id, 0.0) / historical_total,
        )
        for ref_id in refs
    )
    return max(0.0, min(1.0, 1.0 - overlap))

def weighted_group_distance(
    family_distances: dict[FeatureName, float | None],
    weights: dict[str, float],
) -> tuple[float, int]:
    comparable = [
        (feature, distance)
        for feature, distance in family_distances.items()
        if distance is not None and feature.value in weights
    ]
    if not comparable:
        return 0.0, 0
    total_weight = sum(weights[feature.value] for feature, _distance in comparable)
    distance = sum(
        weights[feature.value] * float(value) for feature, value in comparable
    ) / total_weight
    return distance, len(comparable)

def profile_maturity(*, positive_pair_count: int, has_onboarding: bool) -> ProfileMaturity:
    if positive_pair_count == 0:
        return ProfileMaturity.ONBOARDING_ONLY if has_onboarding else ProfileMaturity.NO_PROFILE
    if positive_pair_count <= 2:
        return ProfileMaturity.SPARSE
    if positive_pair_count <= 9:
        return ProfileMaturity.LIGHT
    return ProfileMaturity.ESTABLISHED

def long_term_decay(signal: SnapshotSignal, as_of: datetime) -> float:
    return recency_multiplier(
        signal.occurred_at,
        data_cutoff_at=as_of,
        action=signal.action,
    )

def short_term_decay(signal: SnapshotSignal, as_of: datetime) -> float:
    if signal.occurred_at is None:
        return 0.0
    age_seconds = max(
        (
            normalize_datetime(as_of)
            - normalize_datetime(signal.occurred_at)
        ).total_seconds(),
        0.0,
    )
    age_days = age_seconds / 86400.0
    return 0.5 ** (age_days / SHORT_TERM_HALF_LIFE_DAYS)

def ref_id_sort_key(ref_id: str) -> tuple[int, int | str]:
    try:
        return 0, int(ref_id)
    except ValueError:
        return 1, ref_id
