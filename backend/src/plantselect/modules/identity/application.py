from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from hmac import digest
from secrets import token_urlsafe
from uuid import UUID, uuid4

from plantselect.messaging import Command, Event
from plantselect.modules.identity.domain import (
    Forbidden, InvalidCredentials, Principal, Role, User, UserNotFound, VersionConflict,
)


SESSION_TTL = timedelta(hours=12)


def token_hash(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def csrf_token(token: str) -> str:
    return digest(token.encode(), b"plantselect csrf v1", "sha256").hex()


@dataclass(frozen=True)
class Register(Command):
    email: str
    password: str


@dataclass(frozen=True)
class Login(Command):
    email: str
    password: str
    previous_token: str | None = None


@dataclass(frozen=True)
class Logout(Command):
    token: str


@dataclass(frozen=True)
class SetRoles(Command):
    actor: Principal
    user_id: UUID
    roles: frozenset[Role]
    expected_version: int


@dataclass(frozen=True)
class BootstrapAdmin(Command):
    email: str


class IdentityService:
    def __init__(self, unit_of_work, passwords):
        self.unit_of_work = unit_of_work
        self.passwords = passwords
        self.dummy_hash = passwords.hash(token_urlsafe(32))

    def register(self, command, uow):
        user = User(
            uuid4(), command.email, self.passwords.hash(command.password),
            frozenset({Role.BUYER}), True, 1,
        )
        uow.identity.add(user)
        self._emit(uow, command, "UserRegistered", user)
        return user

    def login(self, command, uow):
        user = uow.identity.by_email(command.email)
        valid = self.passwords.verify(user.password_hash if user else self.dummy_hash, command.password)
        if not valid or user is None or not user.active:
            raise InvalidCredentials("Incorrect email or password")
        now = datetime.now(timezone.utc)
        token = token_urlsafe(32)
        if command.previous_token:
            uow.identity.revoke_session(token_hash(command.previous_token), now)
        uow.identity.create_session(
            id=uuid4(), user_id=user.id, token_hash=token_hash(token),
            expires_at=now + SESSION_TTL,
        )
        return user, token

    def current_user(self, token):
        if not token:
            raise InvalidCredentials("Authentication required")
        with self.unit_of_work() as uow:
            user = uow.identity.for_session(token_hash(token), datetime.now(timezone.utc))
        if user is None:
            raise InvalidCredentials("Authentication required")
        return user

    def logout(self, command, uow):
        uow.identity.revoke_session(token_hash(command.token), datetime.now(timezone.utc))

    def list_users(self, *, actor, limit, after, active, role):
        self._require_admin(actor)
        with self.unit_of_work() as uow:
            return uow.identity.page(limit=limit, after=after, active=active, role=role)

    def set_roles(self, command, uow):
        self._require_admin(command.actor)
        target = uow.identity.get(command.user_id, lock=True)
        if target is None:
            raise UserNotFound("User not found")
        if target.version != command.expected_version:
            raise VersionConflict("The user has changed")
        if target.id == command.actor.id and Role.ADMIN not in command.roles:
            raise Forbidden("Administrators cannot remove their own administrator role")
        return self._change_roles(command, uow, target, command.roles)

    def bootstrap_admin(self, command, uow):
        target = uow.identity.by_email(command.email)
        if target is None or not target.active:
            raise UserNotFound("Active user not found")
        target = uow.identity.get(target.id, lock=True)
        return self._change_roles(command, uow, target, target.roles | {Role.ADMIN})

    def _change_roles(self, command, uow, user, roles):
        if user.roles == roles:
            return user
        uow.identity.replace_roles(user, roles)
        updated = replace(user, roles=roles, version=user.version + 1)
        self._emit(uow, command, "UserRolesChanged", updated)
        return updated

    @staticmethod
    def _require_admin(actor):
        if Role.ADMIN not in actor.roles:
            raise Forbidden("Administrator role required")

    @staticmethod
    def _emit(uow, command, event_type, user):
        uow.add_event(Event(
            event_type, user.id, user.version,
            {"userId": str(user.id), "roles": sorted(user.roles)},
            command.correlation_id, command.command_id,
        ))
