"""Frozen exp-244 inference; metadata/history are caller-provided TRAIN inputs.

No DB, Redis, V7 signal, HTTP call, or evaluation truth dependency.
"""
from .advanced_hybrid import (TwoStageLightFMConfig, PairwiseOntologyConfig,
    two_stage_lightfm_ordering, build_strong_preference_profile, pairwise_ontology_rerank)
from .safe_reranker import SafeRerankConfig, safe_rerank
from .evidence import ontology_evidence

class PinlmEngine:
    def __init__(self, retrieval, ordering, config, feature_rows, edges,
                 ontology_build_id, as_of_timestamp):
        self.retrieval, self.ordering, self.config = retrieval, ordering, config
        self.feature_rows = feature_rows
        self.evidence_bundle = dict(edges=edges, ontology_build_id=ontology_build_id,
            as_of_timestamp=as_of_timestamp)
    def rank(self, input_data):
        seen = {r.movie_id for r in input_data.training_interactions}
        if seen.intersection(input_data.candidate_movie_ids):
            raise ValueError('TRAIN-seen candidate exclusion violated')
        full = self.retrieval.rank_scored(input_data)
        if len(full)!=len(input_data.candidate_movie_ids) or {m for m,_ in full}!=set(input_data.candidate_movie_ids):
            raise ValueError('Retrieval must score the entire user candidate universe')
        retrieval = full[:100]
        ids = [m for m,_ in retrieval[:self.config['fusion']['shortlist_size']]]
        ordered = self.ordering.score_candidates(input_data,ids)
        fused, _ = two_stage_lightfm_ordering(retrieval,ordered,input_data=input_data,
            feature_rows=self.feature_rows,config=TwoStageLightFMConfig(**self.config['fusion']))
        evidence = ontology_evidence(self.evidence_bundle,input_data,ids)
        profile = build_strong_preference_profile(input_data,self.feature_rows)
        pairwise, _ = pairwise_ontology_rerank(fused,evidence,self.feature_rows,profile,
            config=PairwiseOntologyConfig(**self.config['pairwise']))
        final, _ = safe_rerank(pairwise,evidence,config=SafeRerankConfig(**self.config['theme_safe']))
        # Preserve rank order emitted by rerankers (their final scores may tie).
        return final
