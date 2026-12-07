from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

import numpy as np
from lightfm import LightFM
from lightfm.data import Dataset

from .types import TrainingInput


@dataclass(frozen=True, slots=True)
class LightFMConfig:
    feature_families: tuple[str, ...] = ("genre",)
    semantic_user_profile: bool = False
    # None preserves the historical behavior: all selected item families also
    # enter the user profile.  A subset lets experiments isolate item-only
    # semantics without changing the item representation.
    user_feature_families: tuple[str, ...] | None = None
    no_components: int = 32
    epochs: int = 20
    learning_rate: float = 0.05
    user_alpha: float = 0.0
    item_alpha: float = 0.0
    max_sampled: int = 10
    loss: str = "warp"
    warp_kos_k: int = 5
    warp_kos_n: int = 10
    pinned_weight: float = 4.0
    saved_weight: float = 6.0
    recency_strength: float = 0.0
    random_state: int = 42
    family_weights: tuple[tuple[str, float], ...] = ()
    actor_limit: int = 10
    keyword_limit: int = 20
    actor_min_movie_occurrence: int = 1
    actor_max_frequency_percentile: float | None = None
    item_feature_normalization: str = "lightfm_default"
    identity_weight: float = 1.0
    family_masses: tuple[tuple[str, float], ...] = ()
    actor_idf_strength: float = 0.0
    keyword_idf_strength: float = 0.0
    user_profile_mode: str = "dense_v1"
    user_identity_weight: float = 1.0
    user_family_masses: tuple[tuple[str, float], ...] = ()
    user_profile_min_occurrence: int = 2
    user_profile_min_saved: int = 1
    user_profile_top_k_per_family: int = 5

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def family_weight_map(self) -> dict[str, float]:
        return dict(self.family_weights)

    @property
    def family_mass_map(self) -> dict[str, float]:
        return dict(self.family_masses)

    @property
    def user_family_mass_map(self) -> dict[str, float]:
        return dict(self.user_family_masses)


@dataclass(slots=True)
class LightFMFit:
    model: LightFM
    dataset: Dataset
    item_features: object
    user_features: object | None
    config: LightFMConfig
    fit_seconds: float
    item_ids: tuple[int, ...]
    interaction_nnz: int

    def score_candidates(
        self, input_data: TrainingInput, candidate_movie_ids: Sequence[int]
    ) -> list[tuple[int, float]]:
        """Score only an explicit shortlist while preserving its input order."""
        user_map, _user_feature_map, item_map, _item_feature_map = self.dataset.mapping()
        user_index = user_map[input_data.user_id]
        candidate_ids = np.asarray(candidate_movie_ids, dtype=np.int64)
        item_indices = np.asarray(
            [item_map[int(value)] for value in candidate_ids], dtype=np.int32
        )
        scores = self.model.predict(
            np.full(item_indices.size, user_index, dtype=np.int32),
            item_indices,
            user_features=self.user_features,
            item_features=self.item_features,
            num_threads=1,
        )
        return [
            (int(movie_id), float(score))
            for movie_id, score in zip(
                candidate_ids.tolist(), np.asarray(scores, dtype=np.float64).tolist()
            )
        ]

    def rank_scored(self, input_data: TrainingInput) -> list[tuple[int, float]]:
        scores = self.score_candidates(input_data, input_data.candidate_movie_ids)
        ordered = sorted(
            scores,
            key=lambda item: (-item[1], item[0]),
        )
        return [(int(movie_id), float(score)) for movie_id, score in ordered]


def train_lightfm(
    inputs: Sequence[TrainingInput],
    *,
    item_ids: Sequence[int],
    feature_rows: Mapping[int, Mapping[str, float]],
    config: LightFMConfig,
) -> LightFMFit:
    """Train a deterministic LightFM model without implicit/ALS dependencies."""
    user_ids = sorted(item.user_id for item in inputs)
    ordered_items = tuple(sorted(int(value) for value in item_ids))
    selected_rows = _select_feature_rows(feature_rows, config=config)
    item_tokens = sorted(
        {token for movie_id in ordered_items for token in selected_rows.get(movie_id, {})}
    )
    user_source_rows = selected_rows
    if config.user_feature_families is not None:
        allowed_user_families = set(config.user_feature_families)
        user_source_rows = {
            movie_id: {
                token: value
                for token, value in row.items()
                if token.split(":", 1)[0] in allowed_user_families
            }
            for movie_id, row in selected_rows.items()
        }
    user_rows = (
        _semantic_user_rows(inputs, user_source_rows, config=config)
        if config.semantic_user_profile
        else None
    )
    user_tokens = sorted(
        {token for row in (user_rows or {}).values() for token in row}
    )

    dataset = Dataset()
    dataset.fit(
        users=user_ids,
        items=ordered_items,
        user_features=user_tokens,
        item_features=item_tokens,
    )
    if not 0.0 <= config.recency_strength < 1.0:
        raise ValueError("recency_strength must be in [0, 1)")
    interactions = []
    for item in inputs:
        positive = sorted(
            (row for row in item.training_interactions if row.rating >= 3.5),
            key=lambda row: (row.timestamp, row.movie_id),
        )
        denominator = max(1, len(positive) - 1)
        for index, row in enumerate(positive):
            position = index / denominator if len(positive) > 1 else 0.5
            recency_multiplier = 1.0 + config.recency_strength * (2.0 * position - 1.0)
            action_weight = (
                config.saved_weight if row.rating == 5.0 else config.pinned_weight
            )
            interactions.append(
                (item.user_id, row.movie_id, action_weight * recency_multiplier)
            )
    interaction_matrix, weight_matrix = dataset.build_interactions(interactions)
    normalize_items = config.item_feature_normalization == "lightfm_default"
    if config.item_feature_normalization not in {"lightfm_default", "family_mass"}:
        raise ValueError(
            f"unknown item feature normalization: {config.item_feature_normalization}"
        )
    item_features = dataset.build_item_features(
        ((movie_id, selected_rows.get(movie_id, {})) for movie_id in ordered_items),
        normalize=normalize_items,
    )
    if not normalize_items:
        item_features = _set_identity_mass(
            item_features,
            entity_ids=ordered_items,
            identity_mapping=dataset.mapping()[3],
            identity_weight=config.identity_weight,
        )
    user_features = (
        dataset.build_user_features(
            ((user_id, user_rows.get(user_id, {})) for user_id in user_ids),
            normalize=config.user_profile_mode != "sparse_v2",
        )
        if user_rows is not None
        else None
    )
    if user_features is not None and config.user_profile_mode == "sparse_v2":
        user_features = _set_identity_mass(
            user_features,
            entity_ids=user_ids,
            identity_mapping=dataset.mapping()[1],
            identity_weight=config.user_identity_weight,
        )
    if config.loss not in {"warp", "bpr", "warp-kos"}:
        raise ValueError(f"unsupported LightFM loss: {config.loss}")
    model = LightFM(
        loss=config.loss,
        no_components=config.no_components,
        learning_rate=config.learning_rate,
        user_alpha=config.user_alpha,
        item_alpha=config.item_alpha,
        max_sampled=config.max_sampled,
        k=config.warp_kos_k,
        n=config.warp_kos_n,
        random_state=config.random_state,
    )
    started = time.perf_counter()
    model.fit(
        interaction_matrix,
        user_features=user_features,
        item_features=item_features,
        # LightFM explicitly rejects sample weights for WARP-kOS.  Keeping this
        # branch visible prevents silently claiming Saved/Pinned weighting was used.
        sample_weight=None if config.loss == "warp-kos" else weight_matrix,
        epochs=config.epochs,
        num_threads=1,
        verbose=False,
    )
    return LightFMFit(
        model=model,
        dataset=dataset,
        item_features=item_features,
        user_features=user_features,
        config=config,
        fit_seconds=time.perf_counter() - started,
        item_ids=ordered_items,
        interaction_nnz=int(interaction_matrix.nnz),
    )


def config_hash(config: LightFMConfig) -> str:
    raw = json.dumps(config.as_dict(), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def _select_feature_rows(
    rows: Mapping[int, Mapping[str, float]],
    *,
    config: LightFMConfig,
) -> dict[int, dict[str, float]]:
    selected_families = set(config.feature_families)
    family_weights = config.family_weight_map
    actor_frequency: dict[str, int] = {}
    token_frequency: dict[str, int] = {}
    for row in rows.values():
        for token in row:
            token_frequency[token] = token_frequency.get(token, 0) + 1
            if token.startswith("actor:"):
                actor_frequency[token] = actor_frequency.get(token, 0) + 1
    actor_max_frequency = None
    if config.actor_max_frequency_percentile is not None and actor_frequency:
        actor_max_frequency = float(
            np.percentile(
                np.asarray(list(actor_frequency.values()), dtype=np.float64),
                config.actor_max_frequency_percentile,
            )
        )
    result: dict[int, dict[str, float]] = {}
    movie_count = max(1, len(rows))
    family_masses = config.family_mass_map
    for movie_id, row in rows.items():
        by_family: dict[str, list[tuple[str, float]]] = {}
        for token, raw_value in row.items():
            family = token.split(":", 1)[0]
            actor_allowed = (
                family != "actor"
                or (
                    actor_frequency.get(token, 0) >= config.actor_min_movie_occurrence
                    and (
                        actor_max_frequency is None
                        or actor_frequency.get(token, 0) <= actor_max_frequency
                    )
                )
            )
            if family in selected_families and raw_value > 0 and actor_allowed:
                value = float(raw_value)
                idf_strength = (
                    config.actor_idf_strength
                    if family == "actor"
                    else config.keyword_idf_strength if family == "keyword" else 0.0
                )
                if idf_strength:
                    idf = math.log(
                        (movie_count + 1.0) / (token_frequency.get(token, 0) + 1.0)
                    ) / max(1e-12, math.log((movie_count + 1.0) / 2.0))
                    value *= (1.0 - idf_strength) + idf_strength * min(
                        1.0, max(0.0, idf)
                    )
                by_family.setdefault(family, []).append((token, value))
        retained: dict[str, float] = {}
        for family, values in by_family.items():
            limit = (
                config.actor_limit
                if family == "actor"
                else config.keyword_limit if family == "keyword" else len(values)
            )
            selected = sorted(values, key=lambda item: (-item[1], item[0]))[:limit]
            if config.item_feature_normalization == "family_mass":
                total = sum(value for _token, value in selected)
                mass = family_masses.get(family, family_weights.get(family, 1.0))
                for token, value in selected:
                    retained[token] = mass * value / total if total > 0 else 0.0
            else:
                for token, value in selected:
                    retained[token] = value * family_weights.get(family, 1.0)
        result[int(movie_id)] = retained
    return result


def _semantic_user_rows(
    inputs: Sequence[TrainingInput],
    item_rows: Mapping[int, Mapping[str, float]],
    *,
    config: LightFMConfig,
) -> dict[int, dict[str, float]]:
    if config.user_profile_mode not in {"dense_v1", "sparse_v2"}:
        raise ValueError(f"unknown user profile mode: {config.user_profile_mode}")
    result: dict[int, dict[str, float]] = {}
    for item in inputs:
        aggregate: dict[str, float] = {}
        occurrences: dict[str, int] = {}
        saved_occurrences: dict[str, int] = {}
        for interaction in item.training_interactions:
            if interaction.rating < 3.5:
                continue
            action_weight = (
                config.saved_weight
                if interaction.rating == 5.0
                else config.pinned_weight
            )
            for token, value in item_rows.get(interaction.movie_id, {}).items():
                aggregate[token] = aggregate.get(token, 0.0) + action_weight * value
                occurrences[token] = occurrences.get(token, 0) + 1
                if interaction.rating == 5.0:
                    saved_occurrences[token] = saved_occurrences.get(token, 0) + 1
        if config.user_profile_mode == "dense_v1":
            total = sum(aggregate.values())
            result[item.user_id] = (
                {token: value / total for token, value in aggregate.items()}
                if total > 0
                else {}
            )
            continue
        by_family: dict[str, list[tuple[str, float]]] = {}
        for token, value in aggregate.items():
            if (
                occurrences.get(token, 0) >= config.user_profile_min_occurrence
                or saved_occurrences.get(token, 0) >= config.user_profile_min_saved
            ):
                by_family.setdefault(token.split(":", 1)[0], []).append((token, value))
        sparse: dict[str, float] = {}
        user_masses = config.user_family_mass_map
        for family, values in by_family.items():
            selected = sorted(values, key=lambda pair: (-pair[1], pair[0]))[
                : config.user_profile_top_k_per_family
            ]
            total = sum(value for _token, value in selected)
            mass = user_masses.get(family, 1.0)
            for token, value in selected:
                sparse[token] = mass * value / total if total > 0 else 0.0
        result[item.user_id] = sparse
    return result


def _set_identity_mass(
    matrix,
    *,
    entity_ids: Sequence[int],
    identity_mapping: Mapping[object, int],
    identity_weight: float,
):
    if not math.isfinite(identity_weight) or identity_weight < 0.0:
        raise ValueError("identity weight must be finite and non-negative")
    mutable = matrix.tolil(copy=True)
    for row_index, entity_id in enumerate(entity_ids):
        mutable[row_index, identity_mapping[entity_id]] = identity_weight
    result = mutable.tocsr()
    result.eliminate_zeros()
    result.sort_indices()
    return result
