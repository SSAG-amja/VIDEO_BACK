"""DB-free runner using the unchanged evaluation_v2 metric implementation.

Requires caller-supplied, licensed cases/artifacts. Does not download data.
"""
from dataclasses import asdict
from .metrics import evaluate_top_k, mean_metrics
from .protocol import PROTOCOL_NAME, relevance
from pinlm_engine.types import TrainingInput, Interaction

def train_inputs(cases):
    return [TrainingInput(c.user_id,tuple(Interaction(r.movie_id,r.rating,r.timestamp)
        for r in c.train)) for c in cases]

def validate_cases(cases, warm_catalog):
    if len({c.user_id for c in cases})!=len(cases): raise ValueError('duplicate users')
    derived = {r.movie_id for c in cases for r in c.train if r.rating>=3.5}
    if set(warm_catalog)!=derived: raise ValueError('Warm catalog must equal TRAIN-positive items')
    for case in cases:
        if not case.train or not case.test: raise ValueError('empty split')
        if max(r.timestamp for r in case.train)>min(r.timestamp for r in case.test):
            raise ValueError('non-chronological split')
        if len(case.train)!=int((len(case.train)+len(case.test))*0.8):
            raise ValueError('80/20 split rounding mismatch')
        if {r.movie_id for r in case.train}&{r.movie_id for r in case.test}:
            raise ValueError('TRAIN/TEST overlap')

def evaluate(cases, warm_catalog, engine):
    cases = tuple(cases)
    warm_catalog = set(warm_catalog)
    validate_cases(cases,warm_catalog)
    rows, per_user = [], {}
    total_positive = eligible_positive = 0
    for case, item in zip(cases,train_inputs(cases)):
        # Candidates depend on TRAIN only, never on positive/test IDs.
        candidates = tuple(sorted(warm_catalog-{r.movie_id for r in case.train}))
        input_data = TrainingInput(item.user_id,item.training_interactions,candidates)
        ranking = engine.rank(input_data)
        ids = [m for m,_ in ranking]
        if len(ids)!=len(set(ids)) or not set(ids).issubset(candidates):
            raise ValueError('invalid ranking')
        if len(ids)<min(10,len(candidates)): raise ValueError('incomplete Top-K')
        # Truth is read only after ranking; it is never passed to engine.
        truth = {r.movie_id:relevance(r.rating) for r in case.test
                 if r.rating>=3.5 and r.movie_id in warm_catalog}
        total_positive += sum(r.rating>=3.5 for r in case.test)
        eligible_positive += len(truth)
        if not truth: continue
        metric = evaluate_top_k(ids,truth)
        rows.append(metric)
        per_user[case.user_id] = asdict(metric)
    return {'protocol':PROTOCOL_NAME,'metrics':mean_metrics(rows),
        'total_users':len(cases),'evaluable_users':len(rows),
        'skipped_no_eligible_positive_users':len(cases)-len(rows),
        'candidate_catalog_size':len(warm_catalog),
        'total_test_positives':total_positive,'eligible_warm_test_positives':eligible_positive,
        'excluded_cold_test_positives':total_positive-eligible_positive,
        'warm_positive_coverage':eligible_positive/total_positive if total_positive else 0,
        'per_user_metrics':per_user}
