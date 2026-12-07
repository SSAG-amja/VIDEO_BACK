from collections import defaultdict
from datetime import datetime, timezone
from .ontology.domain.behavior import SnapshotAction, SnapshotSignal
from .ontology.domain.schemas import OttFilterMode
from .ontology.profiles.profile_builder import assemble_user_runtime_profile
from .ontology.retrieval.ontology_analyzer import build_profile_rows, assemble_candidate_ontology_analyses

def ontology_evidence(bundle, input_data, candidate_ids, *, as_of=None):
    cutoff = datetime.fromtimestamp(as_of or bundle['as_of_timestamp'], timezone.utc)
    signals = []
    for row in input_data.training_interactions:
        action = (SnapshotAction.SAVED if row.rating == 5 else SnapshotAction.PINNED
                  if row.rating >= 3.5 else SnapshotAction.PASSED if row.rating <= 1.5 else None)
        if action:
            signals.append(SnapshotSignal(input_data.user_id, row.movie_id, action,
                           datetime.fromtimestamp(row.timestamp, timezone.utc)))
    profile = assemble_user_runtime_profile(user_id=input_data.user_id,
        ontology_build_id=bundle['ontology_build_id'], as_of=cutoff, signals=signals,
        onboarding_genre_ids=frozenset(), subscribed_ott_ids=frozenset(),
        edges_by_movie=bundle['edges'], model_user_known=True, ott_mode=OttFilterMode.ALL).bundle
    indexed = defaultdict(list)
    for relation, feature, node, ref, scope, direction, score in build_profile_rows(profile):
        indexed[(relation, ref)].append((feature, scope, direction, score))
    aggregates = {}
    for movie_id in candidate_ids:
        for edge in bundle['edges'].get(movie_id, ()):
            for family, scope, direction, score in indexed.get((edge.relation_type, edge.ref_id), ()):
                key = (movie_id, family, scope, direction)
                value = score * edge.edge_strength
                current = aggregates.setdefault(key, [0.0, 0.0, 0])
                current[0] += value
                current[1] = max(current[1], value)
                current[2] += 1
    analyses = assemble_candidate_ontology_analyses(candidate_movie_ids=candidate_ids,
        aggregate_rows=[(*key,*value) for key,value in aggregates.items()],
        streaming_ott_rows=(), subscribed_ott_ids=frozenset())
    return {a.movie_id:{s.feature.value:{'positive':s.long_positive_score,'negative':s.long_negative_score,
                        'positive_matches':s.long_positive_match_count,'negative_matches':s.long_negative_match_count}
                        for s in a.type_scores} for a in analyses}
