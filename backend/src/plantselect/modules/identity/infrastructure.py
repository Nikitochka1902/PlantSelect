from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from plantselect.infrastructure.database import auth_sessions, user_roles, users
from plantselect.modules.identity.domain import EmailTaken, Role, User, VersionConflict


class SqlIdentityRepository:
    def __init__(self, session):
        self.session = session

    def _user(self, row):
        if row is None:
            return None
        codes = self.session.scalars(
            select(user_roles.c.role_code).where(user_roles.c.user_id == row.id)
        )
        return User(row.id, row.email, row.password_hash,
                    frozenset(Role(code) for code in codes), row.active, row.version)

    def get(self, user_id, *, lock=False):
        query = select(users).where(users.c.id == user_id)
        if lock:
            query = query.with_for_update()
        return self._user(self.session.execute(query).one_or_none())

    def by_email(self, email):
        return self._user(self.session.execute(
            select(users).where(users.c.email == email)
        ).one_or_none())

    def add(self, user):
        created = self.session.scalar(
            pg_insert(users).values(
                id=user.id, email=user.email, password_hash=user.password_hash,
                active=user.active, version=user.version,
            ).on_conflict_do_nothing(index_elements=[users.c.email]).returning(users.c.id)
        )
        if created is None:
            raise EmailTaken("Email already registered")
        self._insert_roles(user.id, user.roles)

    def _insert_roles(self, user_id, roles):
        if roles:
            self.session.execute(insert(user_roles), [
                {"user_id": user_id, "role_code": role.value} for role in sorted(roles)
            ])

    def replace_roles(self, user, roles):
        updated = self.session.scalar(
            update(users).where(users.c.id == user.id, users.c.version == user.version)
            .values(version=user.version + 1).returning(users.c.id)
        )
        if updated is None:
            raise VersionConflict("The user has changed")
        self.session.execute(delete(user_roles).where(user_roles.c.user_id == user.id))
        self._insert_roles(user.id, roles)

    def page(self, *, limit, after=None, active=None, role=None):
        query = select(users).order_by(users.c.id).limit(limit)
        if after is not None:
            query = query.where(users.c.id > after)
        if active is not None:
            query = query.where(users.c.active == active)
        if role is not None:
            query = query.where(users.c.id.in_(
                select(user_roles.c.user_id).where(user_roles.c.role_code == role.value)
            ))
        return [self._user(row) for row in self.session.execute(query)]

    def create_session(self, *, id, user_id, token_hash, expires_at):
        self.session.execute(insert(auth_sessions).values(
            id=id, user_id=user_id, token_hash=token_hash, expires_at=expires_at,
        ))

    def for_session(self, token_hash, now):
        row = self.session.execute(
            select(users).join(auth_sessions, auth_sessions.c.user_id == users.c.id)
            .where(auth_sessions.c.token_hash == token_hash,
                   auth_sessions.c.expires_at > now, auth_sessions.c.revoked_at.is_(None),
                   users.c.active)
        ).one_or_none()
        return self._user(row)

    def revoke_session(self, token_hash, now):
        self.session.execute(update(auth_sessions).where(
            auth_sessions.c.token_hash == token_hash, auth_sessions.c.revoked_at.is_(None)
        ).values(revoked_at=now))


class Argon2Passwords:
    def __init__(self):
        self.hasher = PasswordHasher()

    def hash(self, password: str) -> str:
        return self.hasher.hash(password)

    def verify(self, encoded: str, password: str) -> bool:
        try:
            return self.hasher.verify(encoded, password)
        except (InvalidHashError, VerificationError):
            return False
