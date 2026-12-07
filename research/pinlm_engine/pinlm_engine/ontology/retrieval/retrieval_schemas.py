from __future__ import annotations

from pinlm_engine.ontology.domain.feature_registry import FeatureName

from enum import StrEnum

from dataclasses import dataclass

from dataclasses import field

import math

class ProfileScope(StrEnum):
    LONG_TERM = "long_term"
    SHORT_TERM = "short_term"

@dataclass(frozen=True, slots=True)
class OntologyTypeScore:
    feature: FeatureName
    long_positive_score: float = 0.0
    long_negative_score: float = 0.0
    short_positive_score: float = 0.0
    short_negative_score: float = 0.0
    long_positive_match_count: int = 0
    long_negative_match_count: int = 0
    short_positive_match_count: int = 0
    short_negative_match_count: int = 0

    def __post_init__(self) -> None:
        for name, value in (
            ("long_positive_score", self.long_positive_score),
            ("long_negative_score", self.long_negative_score),
            ("short_positive_score", self.short_positive_score),
            ("short_negative_score", self.short_negative_score),
        ):
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"ontology {name} must be finite and non-negative")
        for name, value in (
            ("long_positive_match_count", self.long_positive_match_count),
            ("long_negative_match_count", self.long_negative_match_count),
            ("short_positive_match_count", self.short_positive_match_count),
            ("short_negative_match_count", self.short_negative_match_count),
        ):
            if value < 0:
                raise ValueError(f"ontology {name} cannot be negative")

@dataclass(frozen=True, slots=True)
class OttCandidateEvidence:
    streaming_ott_ids: frozenset[int] = field(default_factory=frozenset)
    subscribed_streaming_ott_ids: frozenset[int] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if any(value <= 0 for value in self.streaming_ott_ids):
            raise ValueError("streaming OTT IDs must be positive")
        if not self.subscribed_streaming_ott_ids <= self.streaming_ott_ids:
            raise ValueError("subscribed streaming OTT IDs must be available")

@dataclass(frozen=True, slots=True)
class CandidateOntologyAnalysis:
    movie_id: int
    type_scores: tuple[OntologyTypeScore, ...]
    long_positive_total: float
    long_negative_total: float
    short_positive_total: float
    short_negative_total: float
    ott: OttCandidateEvidence
    repetition_features: CandidateFeatureSet = field(default_factory=lambda: CandidateFeatureSet())

    def __post_init__(self) -> None:
        if self.movie_id <= 0:
            raise ValueError("ontology analysis movie ID must be positive")
        if len({item.feature for item in self.type_scores}) != len(self.type_scores):
            raise ValueError("ontology analysis feature types must be unique")
        for value in (
            self.long_positive_total,
            self.long_negative_total,
            self.short_positive_total,
            self.short_negative_total,
        ):
            if not math.isfinite(value) or value < 0:
                raise ValueError("ontology analysis totals must be finite and non-negative")

@dataclass(frozen=True, slots=True)
class CandidateFeatureSet:
    genre: frozenset[str] = field(default_factory=frozenset)
    actor: frozenset[str] = field(default_factory=frozenset)
    director: frozenset[str] = field(default_factory=frozenset)
    theme: frozenset[str] = field(default_factory=frozenset)
    mood: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        for values in (self.genre, self.actor, self.director, self.theme, self.mood):
            if any(not value.strip() for value in values):
                raise ValueError("candidate repetition feature IDs cannot be empty")
