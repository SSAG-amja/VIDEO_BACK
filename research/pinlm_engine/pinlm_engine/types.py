from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Interaction:
    movie_id: int
    rating: float
    timestamp: int


@dataclass(frozen=True, slots=True)
class TrainingInput:
    user_id: int
    training_interactions: tuple[Interaction, ...]
    candidate_movie_ids: tuple[int, ...] = ()
