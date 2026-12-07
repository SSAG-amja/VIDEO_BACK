from __future__ import annotations

from dataclasses import dataclass


PROTOCOL_NAME = "service_topk_v1_ml20m_80_20"
DATASET_NAME = "MovieLens-20M"
COHORT_NAME = "v3-long-term-users-v1-ml20m"
COHORT_SIZE = 500
COHORT_SEED = 20260908
TRAIN_RATIO = 0.8
TEST_RATIO = 0.2
POSITIVE_RATING_MIN = 3.5
TOP_K = 10

OFFICIAL_ZIP_URL = "https://files.grouplens.org/datasets/movielens/ml-20m.zip"
FALLBACK_ZIP_URL = "http://files.grouplens.org/datasets/movielens/ml-20m.zip"
OFFICIAL_MD5_URL = f"{OFFICIAL_ZIP_URL}.md5"
FALLBACK_MD5_URL = f"{FALLBACK_ZIP_URL}.md5"
MINIMUM_ZIP_BYTES = 100_000_000

REQUIRED_FILES = (
    "ratings.csv",
    "movies.csv",
    "tags.csv",
    "links.csv",
    "genome-scores.csv",
    "genome-tags.csv",
)
PRIMARY_FILES = ("ratings.csv", "movies.csv", "tags.csv", "links.csv")


@dataclass(frozen=True, slots=True)
class CohortRule:
    """The existing 32M long-term-user selection policy, unchanged."""

    min_mapped_ratings: int = 100
    min_train_positives: int = 20
    min_test_positives: int = 10
    focus: str = "below-median train-positive genre entropy"
    balancing: str = "dominant-genre round-robin"
    ordering: str = "stable sha256(seed:userId)"


def rating_label(rating: float) -> str:
    if rating == 5.0:
        return "saved"
    if 3.5 <= rating <= 4.5:
        return "pinned"
    if 2.0 <= rating <= 3.0:
        return "neutral"
    if 0.5 <= rating <= 1.5:
        return "pass"
    raise ValueError(f"unsupported MovieLens rating: {rating}")


def relevance(rating: float) -> int:
    label = rating_label(rating)
    return 2 if label == "saved" else 1 if label == "pinned" else 0
