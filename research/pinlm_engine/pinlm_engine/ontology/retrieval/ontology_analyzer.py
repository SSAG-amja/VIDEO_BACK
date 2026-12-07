from __future__ import annotations

from pinlm_engine.ontology.retrieval.retrieval_schemas import CandidateFeatureSet

from pinlm_engine.ontology.retrieval.retrieval_schemas import CandidateOntologyAnalysis

from pinlm_engine.ontology.domain.schemas import FeatureDirection

from pinlm_engine.ontology.domain.feature_registry import FeatureName

from collections.abc import Iterable

from pinlm_engine.ontology.retrieval.retrieval_schemas import OntologyTypeScore

from pinlm_engine.ontology.retrieval.retrieval_schemas import OttCandidateEvidence

from pinlm_engine.ontology.domain.schemas import ProfileFeatureSignal

from pinlm_engine.ontology.retrieval.retrieval_schemas import ProfileScope

from collections.abc import Sequence

from pinlm_engine.ontology.domain.schemas import UserProfileBundle

from pinlm_engine.ontology.profiles.profile_builder import build_onboarding_feature_signals

from collections import defaultdict

from pinlm_engine.ontology.domain.feature_registry import get_feature_definition

import math

ANALYZER_FEATURE_ORDER = (
    FeatureName.GENRE,
    FeatureName.KEYWORD,
    FeatureName.ACTOR,
    FeatureName.DIRECTOR,
    FeatureName.THEME,
    FeatureName.MOOD,
)

def build_profile_rows(
    profile: UserProfileBundle,
    *,
    include_onboarding: bool = False,
) -> tuple[tuple[str, str, str, str, str, str, float], ...]:
    rows: dict[tuple[str, str, str, str, str, str], float] = {}
    groups = [
        (ProfileScope.LONG_TERM, FeatureDirection.POSITIVE, profile.long_term.positive_features),
        (ProfileScope.LONG_TERM, FeatureDirection.NEGATIVE, profile.long_term.negative_features),
        (ProfileScope.SHORT_TERM, FeatureDirection.POSITIVE, profile.short_term.positive_features),
        (ProfileScope.SHORT_TERM, FeatureDirection.NEGATIVE, profile.short_term.negative_features),
    ]
    if include_onboarding:
        groups.insert(
            0,
            (
                ProfileScope.LONG_TERM,
                FeatureDirection.POSITIVE,
                build_onboarding_feature_signals(profile.onboarding),
            ),
        )
    for scope, direction, features in groups:
        for signal in features:
            relation_type, node_type = _profile_relation(signal)
            key = (
                relation_type,
                signal.feature.value,
                node_type,
                signal.ref_id,
                scope.value,
                direction.value,
            )
            rows[key] = max(rows.get(key, 0.0), float(signal.score))
    return tuple((*key, score) for key, score in sorted(rows.items()))

def assemble_candidate_ontology_analyses(
    *,
    candidate_movie_ids: Sequence[int],
    aggregate_rows: Iterable[tuple],
    streaming_ott_rows: Iterable[tuple[int, int]],
    subscribed_ott_ids: frozenset[int],
    repetition_feature_rows: Iterable[tuple[int, str, str]] = (),
    aggregate_scores_are_budgeted: bool = False,
) -> tuple[CandidateOntologyAnalysis, ...]:
    values: dict[tuple[int, FeatureName], dict[tuple[ProfileScope, FeatureDirection], tuple[float, int]]] = {}
    for movie_id, feature_name, scope, direction, raw_score, peak_score, match_count in aggregate_rows:
        feature = FeatureName(str(feature_name))
        damped_score = (
            round(float(raw_score), 8)
            if aggregate_scores_are_budgeted
            else _damped_type_score(float(raw_score), float(peak_score))
        )
        values.setdefault((int(movie_id), feature), {})[
            (ProfileScope(str(scope)), FeatureDirection(str(direction)))
        ] = (damped_score, int(match_count))

    streaming_by_movie: dict[int, set[int]] = defaultdict(set)
    for movie_id, ott_id in streaming_ott_rows:
        streaming_by_movie[int(movie_id)].add(int(ott_id))

    repetition_by_movie: dict[int, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for movie_id, feature_name, ref_id in repetition_feature_rows:
        repetition_by_movie[int(movie_id)][str(feature_name)].add(str(ref_id))

    analyses: list[CandidateOntologyAnalysis] = []
    for movie_id in candidate_movie_ids:
        type_scores: list[OntologyTypeScore] = []
        for feature in ANALYZER_FEATURE_ORDER:
            scoped = values.get((int(movie_id), feature), {})
            long_positive = scoped.get((ProfileScope.LONG_TERM, FeatureDirection.POSITIVE), (0.0, 0))
            long_negative = scoped.get((ProfileScope.LONG_TERM, FeatureDirection.NEGATIVE), (0.0, 0))
            short_positive = scoped.get((ProfileScope.SHORT_TERM, FeatureDirection.POSITIVE), (0.0, 0))
            short_negative = scoped.get((ProfileScope.SHORT_TERM, FeatureDirection.NEGATIVE), (0.0, 0))
            type_scores.append(
                OntologyTypeScore(
                    feature=feature,
                    long_positive_score=long_positive[0],
                    long_negative_score=long_negative[0],
                    short_positive_score=short_positive[0],
                    short_negative_score=short_negative[0],
                    long_positive_match_count=long_positive[1],
                    long_negative_match_count=long_negative[1],
                    short_positive_match_count=short_positive[1],
                    short_negative_match_count=short_negative[1],
                )
            )
        streaming_ids = frozenset(streaming_by_movie.get(int(movie_id), ()))
        analyses.append(
            CandidateOntologyAnalysis(
                movie_id=int(movie_id),
                type_scores=tuple(type_scores),
                long_positive_total=sum(item.long_positive_score for item in type_scores),
                long_negative_total=sum(item.long_negative_score for item in type_scores),
                short_positive_total=sum(item.short_positive_score for item in type_scores),
                short_negative_total=sum(item.short_negative_score for item in type_scores),
                ott=OttCandidateEvidence(
                    streaming_ott_ids=streaming_ids,
                    subscribed_streaming_ott_ids=streaming_ids & subscribed_ott_ids,
                ),
                repetition_features=CandidateFeatureSet(
                    genre=frozenset(repetition_by_movie[int(movie_id)][FeatureName.GENRE.value]),
                    actor=frozenset(repetition_by_movie[int(movie_id)][FeatureName.ACTOR.value]),
                    director=frozenset(
                        repetition_by_movie[int(movie_id)][FeatureName.DIRECTOR.value]
                    ),
                    theme=frozenset(repetition_by_movie[int(movie_id)][FeatureName.THEME.value]),
                    mood=frozenset(repetition_by_movie[int(movie_id)][FeatureName.MOOD.value]),
                ),
            )
        )
    return tuple(analyses)

def _profile_relation(signal: ProfileFeatureSignal) -> tuple[str, str]:
    definition = get_feature_definition(signal.feature)
    relations = definition.ontology_relations
    if len(relations) != 1:
        raise ValueError(f"profile feature requires one ontology relation feature={signal.feature.value}")
    if definition.ontology_node_type is None:
        raise ValueError(f"profile feature requires an ontology node type feature={signal.feature.value}")
    return relations[0], definition.ontology_node_type

def _damped_type_score(raw_score: float, peak_score: float) -> float:
    if not math.isfinite(raw_score) or not math.isfinite(peak_score):
        raise ValueError("ontology aggregate scores must be finite")
    if raw_score <= 0.0 or peak_score <= 0.0:
        return 0.0
    return round(peak_score * (1.0 + math.log(max(raw_score / peak_score, 1.0))), 8)
