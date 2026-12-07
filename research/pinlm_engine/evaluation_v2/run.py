"""Explicit opt-in local evaluation. Nothing runs on import."""
import argparse
import json
from pathlib import Path
from .io import load_cases, write_json
from .portable import evaluate, train_inputs, validate_cases

def main():
    parser = argparse.ArgumentParser(description='V9 evaluation using user-supplied licensed snapshots')
    parser.add_argument('--artifacts',type=Path,required=True)
    parser.add_argument('--metadata',type=Path,required=True)
    parser.add_argument('--config',type=Path,default=Path('config/exp244.json'))
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    if args.output.exists(): raise SystemExit('Refusing to overwrite an existing result')
    cases = load_cases(args.artifacts)
    warm = set(json.loads((args.artifacts/'warm_candidate_catalog.json').read_text()))
    validate_cases(cases,warm)
    config = json.loads(args.config.read_text())
    metadata = json.loads(args.metadata.read_text())
    from pinlm_engine.lightfm_core import LightFMConfig, train_lightfm
    from pinlm_engine.ontology.profiles.profile_builder import GraphProfileEdge
    from pinlm_engine.ontology.domain.feature_registry import FeatureName
    from pinlm_engine.engine import PinlmEngine
    rows = {int(k):v for k,v in metadata['feature_rows'].items()}
    if not warm.issubset(rows): raise ValueError('Metadata missing a warm item; no silent filtering allowed')
    edges = {int(k):tuple(GraphProfileEdge(**{**row,'feature':FeatureName(row['feature'])})
             for row in values) for k,values in metadata['edges'].items()}
    training = train_inputs(cases)
    fits = {lane:train_lightfm(training,item_ids=sorted(warm),feature_rows=rows,
             config=LightFMConfig(**config[lane+'_lightfm'])) for lane in ('retrieval','ordering')}
    cutoff = max(r.timestamp for item in training for r in item.training_interactions)+1
    engine = PinlmEngine(fits['retrieval'],fits['ordering'],config,rows,edges,
                      metadata['ontology_build_id'],cutoff)
    result = evaluate(cases,warm,engine)
    result['reproduction_status'] = 'Portable run; historical identity requires matching split AND metadata snapshots'
    write_json(args.output,result)
    print(json.dumps(result['metrics'],indent=2))

if __name__=='__main__': main()
