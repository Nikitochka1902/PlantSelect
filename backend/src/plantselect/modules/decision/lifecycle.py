from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum


GUEST_TTL = timedelta(hours=24)
SNAPSHOT_VERSION = 1


class Outcome(StrEnum):
    EMPTY = "EMPTY"
    SINGLE = "SINGLE"
    RANKED = "RANKED"


class Mode(StrEnum):
    SIMPLE = "SIMPLE"
    ADVANCED = "ADVANCED"
    RESEARCH = "RESEARCH"


class RerunSource(StrEnum):
    SNAPSHOT = "SNAPSHOT"
    LIVE = "LIVE"


class DecisionError(Exception):
    status = 400
    code = "DECISION_ERROR"


class RecommendationNotFound(DecisionError):
    status = 404
    code = "RECOMMENDATION_NOT_FOUND"


class InvalidRecommendation(DecisionError):
    status = 422
    code = "INVALID_RECOMMENDATION"


class SnapshotUnavailable(DecisionError):
    status = 409
    code = "SNAPSHOT_UNAVAILABLE"


class IdempotencyConflict(DecisionError):
    status = 409
    code = "IDEMPOTENCY_CONFLICT"


@dataclass(frozen=True)
class DecisionOutput:
    recommendation: dict
    created: bool = True
    guest_token: str | None = None
