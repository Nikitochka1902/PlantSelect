from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    BUYER = "BUYER"
    EXPERT = "EXPERT"
    ADMIN = "ADMIN"


@dataclass(frozen=True)
class User:
    id: UUID
    email: str
    password_hash: str
    roles: frozenset[Role]
    active: bool
    version: int


@dataclass(frozen=True)
class Principal:
    id: UUID
    roles: frozenset[Role]


class IdentityError(Exception):
    status = 400
    code = "IDENTITY_ERROR"


class InvalidCredentials(IdentityError):
    status = 401
    code = "INVALID_CREDENTIALS"


class Forbidden(IdentityError):
    status = 403
    code = "FORBIDDEN"


class UserNotFound(IdentityError):
    status = 404
    code = "USER_NOT_FOUND"


class EmailTaken(IdentityError):
    status = 409
    code = "EMAIL_TAKEN"


class VersionConflict(IdentityError):
    status = 409
    code = "VERSION_CONFLICT"


class RateLimited(IdentityError):
    status = 429
    code = "RATE_LIMITED"
