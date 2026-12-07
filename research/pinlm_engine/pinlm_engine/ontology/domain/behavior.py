from __future__ import annotations

from enum import StrEnum

from pinlm_engine.ontology.config import TRAINING_MISSING_TIMESTAMP_MULTIPLIERS

from pinlm_engine.ontology.config import TRAINING_RECENCY_HALF_LIFE_DAYS

from pinlm_engine.ontology.config import TRAINING_RECENCY_MIN_MULTIPLIER

from dataclasses import dataclass

from datetime import datetime

from datetime import timezone

class SnapshotAction(StrEnum):
    FAVORITE = "favorite"
    WATCHED = "watched"
    SAVED = "saved"
    PINNED = "pinned"
    PASSED = "passed"

@dataclass(frozen=True, slots=True)
class SnapshotSignal:
    user_id: int
    movie_id: int
    action: SnapshotAction
    occurred_at: datetime | None

def recency_multiplier(
    occurred_at: datetime | None,
    *,
    data_cutoff_at: datetime,
    action: SnapshotAction,
) -> float:
    action_name = action.value
    if occurred_at is None:
        return TRAINING_MISSING_TIMESTAMP_MULTIPLIERS[action_name]
    half_life_days = TRAINING_RECENCY_HALF_LIFE_DAYS[action_name]
    if half_life_days is None:
        return 1.0
    cutoff_at = normalize_datetime(data_cutoff_at)
    action_at = normalize_datetime(occurred_at)
    age_days = max((cutoff_at - action_at).total_seconds(), 0.0) / 86_400.0
    return max(
        TRAINING_RECENCY_MIN_MULTIPLIER,
        0.5 ** (age_days / half_life_days),
    )

def normalize_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)

def optional_datetime_sort_value(value: datetime | None) -> datetime:
    return value or datetime.min

def signal_sort_key(signal: SnapshotSignal) -> tuple[int, int, str, datetime]:
    return (
        signal.user_id,
        signal.movie_id,
        signal.action.value,
        optional_datetime_sort_value(signal.occurred_at),
    )
