# Publication/license review — 2026-12-07

This records the official terms inspected for this package. It does not invent a
license for team code or treat dataset permission as interchangeable with library
permission.

| Component | Decision for this preparation |
|---|---|
| LightFM 1.17 library | Apache-2.0 permits distribution subject to its conditions. Dependency only; library source/binary is not bundled. License copy is in `licenses/`. Preserve applicable notices and identify changes if redistributing modified LightFM. |
| PINLM engine/evaluator code | Published at the repository owner request with team attribution and source provenance. No new blanket reuse license is assigned; Apache-2.0 on LightFM does not license the whole PINLM project. |
| MovieLens-20M files or subsets | Excluded. Official terms require separate permission for redistribution. A 500-user subset, split CSV, interaction cache, or embedded training history is still data redistribution. Research use also requires acknowledgement; commercial/revenue-bearing use requires permission. |
| MovieLens-trained weights | Local-only pending clarification. The dataset README does not explicitly resolve public distribution of trained weights; do not claim either automatic permission or a categorical weights ban. Ask GroupLens specifically about non-commercial trained weights without raw interactions. |
| TMDB metadata/derived features | Excluded. The current official API terms restrict ML/AI use, training/validation, derivative use and provision of cached training datasets under the standard license. Check the actually applicable agreement and obtain express authorization covering this use before publishing metadata-backed weights/demo. Free non-commercial API access plus attribution is not sufficient evidence of ML permission. |
| Historical aggregate metrics/config/synthetic examples | Included, without per-user records or metadata extracts. No new evaluation was performed. |

## Official sources checked

- LightFM 1.17 Apache-2.0: https://github.com/lyst/lightfm/blob/1.17/LICENSE
- MovieLens-20M Usage License: https://files.grouplens.org/datasets/movielens/ml-20m-README.html
- TMDB API Terms, sections 1.A, 1.C and 2.A: https://www.themoviedb.org/api-terms-of-use
- TMDB attribution/FAQ: https://developer.themoviedb.org/docs/faq

The TMDB terms were retrieved directly with HTTPS on the review date because the
web text tool could not open that page. A local evidence hash is kept outside the
upload directory. This is a check of the current terms, not a conclusion about the
legal status of past work under a historical/separate agreement.

## Release boundary

This research folder contains source/config/docs/aggregate results/synthetic tests only.
Local trained model arrays, matrices and mappings are not published in this branch.
Removing raw ratings does not automatically clear rights to learned/derived artifacts.

The original service joblib includes `inputs` (500 users' training histories),
`feature_rows` and `edges`; it is deliberately not part of the package.

## Questions to resolve before weights publication

1. GroupLens: may a non-commercial portfolio publish the trained LightFM weights
   and identity mappings without ratings, split records, or raw MovieLens files?
2. TMDB: does an existing agreement authorize recommendation-model training and
   public distribution of resulting weights/features? If not, request an express
   agreement or use metadata with suitable rights and retrain/re-evaluate.
3. PINLM contributors: agree on code distribution license and contribution credits.

No licensing inquiries were sent. This branch publishes code and aggregate results only; no dataset or pretrained model was uploaded.
