from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Interaction:
    movie_id: int
    movielens_movie_id: int
    tmdb_id: int
    rating: float
    timestamp: int

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Interaction":
        return cls(
            movie_id=int(value["movie_id"]),
            movielens_movie_id=int(value["movielens_movie_id"]),
            tmdb_id=int(value["tmdb_id"]),
            rating=float(value["rating"]),
            timestamp=int(value["timestamp"]),
        )


@dataclass(frozen=True, slots=True)
class UserCase:
    user_id: int
    train: tuple[Interaction, ...]
    test: tuple[Interaction, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "train": [asdict(row) for row in self.train],
            "test": [asdict(row) for row in self.test],
        }

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "UserCase":
        return cls(
            user_id=int(value["user_id"]),
            train=tuple(Interaction.from_dict(row) for row in value["train"]),
            test=tuple(Interaction.from_dict(row) for row in value["test"]),
        )


@dataclass(frozen=True, slots=True)
class ScoredItem:
    movie_id: int
    score: float


@dataclass(frozen=True, slots=True)
class UserMetrics:
    hit_rate_at_10: float
    recall_at_10: float
    dcg_at_10: float
    idcg_at_10: float
    ndcg_at_10: float


@dataclass(frozen=True, slots=True)
class GroundTruthItem:
    movie_id: int
    rating: float
    label: str
    relevance: int
