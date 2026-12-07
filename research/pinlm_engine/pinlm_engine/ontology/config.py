from __future__ import annotations

SHORT_TERM_MIN_DISTINCT_POSITIVE_MOVIES = 3

SHORT_TERM_STRONG_MIN_DISTINCT_MOVIES = 2

SHORT_TERM_STRONG_MIN_WEIGHT = 2.0

PREFERENCE_SHIFT_MIN_HISTORICAL_MOVIES = 5

PREFERENCE_SHIFT_DRIFT_DISTANCE_THRESHOLD = 0.70

PREFERENCE_SHIFT_DISTANCE_NOISE_FLOOR = 0.35

PREFERENCE_SHIFT_PRIMARY_FAMILY_WEIGHTS = {
    "genre": 0.60,
    "theme": 0.25,
    "mood": 0.15,
}

PREFERENCE_SHIFT_SECONDARY_FAMILY_WEIGHTS = {
    "keyword": 0.50,
    "actor": 0.30,
    "director": 0.20,
}

PREFERENCE_SHIFT_PRIMARY_GROUP_WEIGHT = 0.85

PREFERENCE_SHIFT_SECONDARY_ONLY_CAP = 0.35

PROFILE_ACTION_STRENGTHS = {
    "favorite": 0.5,
    "watched": 0.75,
    "saved": 1.0,
    "pinned": 1.0,
    "passed": 1.0,
}

PROFILE_FEATURE_TOP_K = {
    "genre": 6,
    "keyword": 30,
    "actor": 30,
    "director": 12,
    "theme": 12,
    "mood": 10,
}

SHORT_TERM_FEATURE_TOP_K = {
    "genre": 4,
    "keyword": 16,
    "actor": 12,
    "director": 8,
    "theme": 8,
    "mood": 8,
}

PROFILE_FEATURE_SCORE_CAPS = {
    "genre": 4.0,
    "keyword": 3.0,
    "actor": 2.0,
    "director": 3.0,
    "theme": 3.0,
    "mood": 3.0,
}

PROFILE_EVIDENCE_PER_FEATURE = 8

SHORT_TERM_MAX_ACTIONS = 50

SHORT_TERM_WINDOW_DAYS = 30

SHORT_TERM_HALF_LIFE_DAYS = 14.0

TRAINING_RECENCY_HALF_LIFE_DAYS = {
    "favorite": None,
    "watched": 180.0,
    "saved": 365.0,
    "pinned": 365.0,
    "passed": 90.0,
}

TRAINING_RECENCY_MIN_MULTIPLIER = 0.05

TRAINING_MISSING_TIMESTAMP_MULTIPLIERS = {
    "favorite": 1.0,
    "watched": 0.25,
    "saved": 0.25,
    "pinned": 0.25,
    "passed": 0.25,
}
