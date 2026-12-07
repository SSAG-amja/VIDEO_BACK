"""Numeric NPZ checkpoint reader: never deserialize remote pickle/joblib files."""
import json
from pathlib import Path
import numpy as np
from scipy.sparse import load_npz

class MappingView:
    def __init__(self, values):
        self.values = tuple(dict(values[k]) for k in (
            '_user_id_mapping','_user_feature_mapping','_item_id_mapping','_item_feature_mapping'))
    def mapping(self):
        return self.values

def load_lane(directory, lane):
    from lightfm import LightFM
    from .lightfm_core import LightFMConfig, LightFMFit
    directory = Path(directory)
    data = json.loads((directory/f'{lane}-mapping.json').read_text())
    config = LightFMConfig(**data['config'])
    model = LightFM(no_components=config.no_components, loss=config.loss,
        learning_rate=config.learning_rate, user_alpha=config.user_alpha,
        item_alpha=config.item_alpha,max_sampled=config.max_sampled,
        random_state=config.random_state)
    allowed = {f'{side}_{kind}{suffix}' for side in ('user','item')
        for kind in ('embeddings','biases','embedding','bias')
        for suffix in ('','_gradients','_momentum')}
    with np.load(directory/f'{lane}-weights.npz',allow_pickle=False) as archive:
        for key in archive.files:
            if key not in allowed: raise ValueError(f'Unexpected model state: {key}')
            if not np.isfinite(archive[key]).all(): raise ValueError('Non-finite model state')
            setattr(model,key,archive[key])
    dataset = MappingView(data['mappings'])
    user_path = directory/f'{lane}-user-features.npz'
    return LightFMFit(model=model,dataset=dataset,
        item_features=load_npz(directory/f'{lane}-item-features.npz'),
        user_features=load_npz(user_path) if user_path.exists() else None,
        config=config,fit_seconds=data['fit_seconds'],
        item_ids=tuple(dataset.mapping()[2]),interaction_nnz=data['interaction_nnz'])
