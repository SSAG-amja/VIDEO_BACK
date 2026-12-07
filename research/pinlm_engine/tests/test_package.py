import json
import math
import unittest
from pathlib import Path
from pinlm_engine.types import Interaction, TrainingInput
from pinlm_engine.engine import PinlmEngine
from pinlm_engine.evidence import ontology_evidence
from pinlm_engine.ontology.domain.feature_registry import FeatureName
from pinlm_engine.ontology.profiles.profile_builder import GraphProfileEdge
from evaluation_v2.metrics import evaluate_top_k
from evaluation_v2.portable import evaluate, validate_cases
from evaluation_v2.schemas import Interaction as Rating, UserCase

ROOT = Path(__file__).resolve().parents[1]

class FakeLane:
    """Synthetic scores only; no learned weights or real-user records."""
    def rank_scored(self,item):
        return [(m,float(1000-m)) for m in item.candidate_movie_ids]
    def score_candidates(self,item,ids):
        return [(m,float(1000-m)) for m in ids]

class PackageTests(unittest.TestCase):
    def test_metric_formula(self):
        m=evaluate_top_k([10,20,30,40],{20:2,40:1})
        expected=(3/math.log2(3)+1/math.log2(5))/(3+1/math.log2(3))
        self.assertAlmostEqual(m.ndcg_at_10,expected)
        self.assertEqual(m.recall_at_10,1)
        self.assertEqual(m.hit_rate_at_10,1)
        self.assertEqual(evaluate_top_k([10],{20:2}).ndcg_at_10,0)
        self.assertLess(evaluate_top_k([40,20],{20:2,40:1}).ndcg_at_10,1)
        with self.assertRaises(ValueError): evaluate_top_k([10],{})

    def test_synthetic_full_pipeline(self):
        config=json.loads((ROOT/'config/exp244.json').read_text())
        rows={i:{'genre:1':1.0,'actor:7':0.1,'theme:adventure':0.1} for i in range(1,83)}
        edges={i:(GraphProfileEdge(1,i,i,'has_genre',FeatureName.GENRE,'1',1.,1),) for i in rows}
        item=TrainingInput(1,tuple(Interaction(i,5.0,100+i) for i in range(1,9)),tuple(range(9,83)))
        engine=PinlmEngine(FakeLane(),FakeLane(),config,rows,edges,1,200)
        ranking=engine.rank(item)
        self.assertEqual(len(ranking),74)
        self.assertEqual(len(set(m for m,s in ranking)),74)
        self.assertTrue(set(m for m,s in ranking).issubset(item.candidate_movie_ids))
        self.assertEqual(ranking,engine.rank(item))
        evidence=ontology_evidence(engine.evidence_bundle,item,[9,10])
        self.assertTrue(evidence[9]['genre']['positive']>0)
        self.assertTrue(evidence[9]['genre']['positive_matches']>0)
        with self.assertRaises(ValueError):
            engine.rank(TrainingInput(1,item.training_interactions,(1,9)))

    def test_evaluator_train_only_boundary(self):
        def rating(m,t,r=4): return Rating(m,m,m,r,t)
        a=UserCase(1,tuple(rating(i,i) for i in range(1,9)),(rating(9,9,5),rating(10,10)))
        b=UserCase(2,tuple(rating(i,i) for i in range(9,17)),(rating(1,17,5),rating(2,18)))
        class Spy:
            def rank(self,item):
                self.assertions(item)
                return [(m,float(-m)) for m in item.candidate_movie_ids]
            def assertions(self,item):
                assert not hasattr(item,'test')
                assert not {r.movie_id for r in item.training_interactions}.intersection(item.candidate_movie_ids)
        warm=set(range(1,17))
        result=evaluate([a,b],warm,Spy())
        self.assertEqual(result['evaluable_users'],2)
        self.assertEqual(result['metrics']['recall_at_10'],1)
        with self.assertRaises(ValueError): validate_cases([a,b],warm|{999})

if __name__=='__main__': unittest.main()
