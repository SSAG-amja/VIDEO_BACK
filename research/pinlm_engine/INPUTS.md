# External inputs (intentionally not redistributed)

Use the original licensed evaluation_v2 snapshot for reproducibility. The public
code alone is not a replacement for the snapshot, and regenerating metadata from
a newer database may change predictions.

`--artifacts` directory must contain:

- `cases.jsonl.gz`: each JSON line has `user_id`, `train`, `test`. An interaction
  has `movie_id` (PINLM internal ID), `movielens_movie_id`, `tmdb_id`, `rating`,
  `timestamp`. These records must be obtained/reconstructed locally; no records
  are included here.
- `warm_candidate_catalog.json`: a list of PINLM internal IDs derived only from
  these users' TRAIN ratings >=3.5. The runner checks exact equality.

The runner validates nonempty chronological floor(80%)/20% splits, no repeated
user, and no TRAIN/TEST movie overlap. It does not silently remap/filter items.
It accepts an already frozen cohort; it does not reselect users. For the historical
experiment this is the original 500-user cohort, not arbitrary user IDs.

`--metadata` JSON is a caller-owned static snapshot with:

- `ontology_build_id`: positive integer.
- `feature_rows`: `{movie_id: {"genre:<id>": weight, "actor:<id>": weight, ...}}`.
  Preserve the V3 exporter vocabulary/weights and the original warm movie IDs.
- `edges`: `{movie_id: [{ontology_build_id, edge_id, movie_id, relation_type,
  feature, ref_id, edge_strength, family_size}, ...]}`. `feature` is an actual
  registry value such as `genre`; relation types must match the V3 registry.

Do not build movie/user popularity, profiles, or interaction-derived features
from TEST. Profiles and reference timestamps are built from TRAIN only. Include
static edges for TRAIN history movies needed by profiles, not only Top-10 items.

The numeric checkpoint reader `pinlm_engine.checkpoint.load_lane(directory, lane)`
loads only NPZ/JSON/CSR files, never remote pickle. It provides LightFM prediction
for trained identities. It still requires independently supplied TRAIN history,
movie features, and graph edges for full hybrid inference. New service-user
fold-in/API/Redis orchestration is deliberately outside this research package.
