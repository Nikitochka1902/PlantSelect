import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from functools import partial
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, insert, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from plantselect.bootstrap import Settings, compose, create_app
from plantselect.infrastructure.database import auth_sessions, handled_messages, outbox_messages, user_roles, users
from plantselect.infrastructure.transactions import OutboxDispatcher, SqlUnitOfWork
from plantselect.messaging import Event, MessageBus
from plantselect.modules.identity.application import BootstrapAdmin, Register, SetRoles
from plantselect.modules.identity.domain import EmailTaken, Principal, Role, VersionConflict


PASSWORD = "a test password 2026"
PROJECT = Path(__file__).resolve().parents[2]


@pytest.fixture
def database():
    raw = os.getenv("PLANTSELECT_TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Set PLANTSELECT_TEST_DATABASE_URL for PostgreSQL integration tests")
    url = make_url(raw)
    schema = f"plantselect_test_{uuid4().hex}"
    admin_engine = create_engine(url)
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped = url.update_query_dict({"options": f"-csearch_path={schema}"})
    settings = Settings(scoped.render_as_string(hide_password=False))
    migration = Config(str(PROJECT / "backend" / "alembic.ini"))
    migration.attributes["database_url"] = settings.database_url
    engine = create_engine(scoped)
    try:
        command.upgrade(migration, "head")
        yield settings, engine, migration
    finally:
        engine.dispose()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin_engine.dispose()


def credentials(email):
    return {"email": email, "password": PASSWORD}


def register(client, email):
    response = client.post("/api/v1/auth/register", json=credentials(email))
    assert response.status_code == 201, response.text
    return response.json()


def login(client, email):
    response = client.post("/api/v1/auth/login", json=credentials(email))
    assert response.status_code == 200, response.text
    return response


def test_registration_session_rotation_expiry_and_logout(database):
    settings, engine, _ = database
    with TestClient(create_app(settings), base_url="https://testserver") as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200
        assert client.get("/api/v1/users/me").status_code == 401
        buyer = register(client, "Buyer@EXAMPLE.org")
        assert buyer["email"] == "buyer@example.org" and buyer["roles"] == ["BUYER"]

        duplicate = client.post("/api/v1/auth/register", json=credentials("BUYER@example.org"))
        assert duplicate.status_code == 409 and duplicate.json()["code"] == "EMAIL_TAKEN"
        assert client.post("/api/v1/auth/login", json={
            "email": buyer["email"], "password": "wrong"
        }).status_code == 401

        first = login(client, buyer["email"])
        cookie = first.cookies["plantselect_session"]
        assert {"HttpOnly", "Secure", "SameSite=lax", "Path=/api/v1"}.issubset(
            {item.strip() for item in first.headers["set-cookie"].split(";")}
        )
        second = login(client, buyer["email"])
        fresh = second.cookies["plantselect_session"]
        assert fresh != cookie
        with TestClient(create_app(settings), base_url="https://testserver") as other:
            assert other.get("/api/v1/users/me", headers={
                "Cookie": f"plantselect_session={cookie}"
            }).status_code == 401
        assert client.get("/api/v1/users/me").json() == buyer
        assert client.post("/api/v1/auth/logout").status_code == 403
        assert client.post("/api/v1/auth/logout", headers={
            "X-CSRF-Token": second.headers["X-CSRF-Token"]
        }).status_code == 204
        assert client.get("/api/v1/users/me").status_code == 401

        login(client, buyer["email"])
        with engine.begin() as connection:
            hashes = connection.scalars(select(auth_sessions.c.token_hash)).all()
            assert fresh not in hashes and len(hashes) == 3
            hashed_password = connection.scalar(select(users.c.password_hash))
            assert hashed_password.startswith("$argon2id$")
            connection.execute(update(auth_sessions).values(
                expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)
            ))
        assert client.get("/api/v1/users/me").status_code == 401


def test_access_roles_pagination_and_version_conflict(database):
    settings, _, _ = database
    with TestClient(create_app(settings), base_url="https://testserver") as client:
        owner = register(client, "admin@example.org")
        buyer = register(client, "buyer@example.org")
        buyer_auth = login(client, buyer["email"])
        path = f"/api/v1/users/{buyer['id']}/roles"
        payload = {"roles": ["EXPERT"], "expectedVersion": 1}
        assert client.get("/api/v1/users").status_code == 403
        assert client.patch(path, json=payload, headers={
            "X-CSRF-Token": buyer_auth.headers["X-CSRF-Token"]
        }).status_code == 403

        services = compose(settings)
        try:
            services.bus.execute(BootstrapAdmin(owner["email"]))
        finally:
            services.engine.dispose()
        admin_auth = login(client, owner["email"])
        headers = {"X-CSRF-Token": admin_auth.headers["X-CSRF-Token"]}

        assert client.patch(path, json=payload).status_code == 403
        updated = client.patch(path, json=payload, headers=headers)
        assert updated.status_code == 200
        assert updated.json()["version"] == 2 and updated.json()["roles"] == ["EXPERT"]
        assert client.patch(path, json=payload, headers=headers).status_code == 409
        assert client.patch(f"/api/v1/users/{uuid4()}/roles", json=payload, headers=headers).status_code == 404
        assert client.patch(f"/api/v1/users/{owner['id']}/roles", json={
            "roles": ["BUYER"], "expectedVersion": 2
        }, headers=headers).status_code == 403

        page = client.get("/api/v1/users", params={"limit": 1}).json()
        next_page = client.get("/api/v1/users", params={"limit": 1, "cursor": page["nextCursor"]}).json()
        assert {page["items"][0]["id"], next_page["items"][0]["id"]} == {owner["id"], buyer["id"]}
        assert next_page["nextCursor"] is None
        assert [x["id"] for x in client.get("/api/v1/users", params={
            "role": "EXPERT", "status": "active"
        }).json()["items"]] == [buyer["id"]]


def test_validation_and_authentication_rate_limit(database):
    settings, _, _ = database
    with TestClient(create_app(settings), base_url="https://testserver") as client:
        response = client.post("/api/v1/auth/register", json={
            "email": "invalid", "password": "SecretHint", "roles": ["ADMIN"],
        })
        assert response.status_code == 422
        assert response.headers["content-type"] == "application/problem+json"
        assert "SecretHint" not in response.text
        assert {item["field"] for item in response.json()["fieldErrors"]} == {
            "body.email", "body.password", "body.roles",
        }
        for _ in range(10):
            response = client.post("/api/v1/auth/login", json=credentials("unknown@example.org"))
            assert response.status_code == 401
        limited = client.post("/api/v1/auth/login", json=credentials("unknown@example.org"))
        assert limited.status_code == 429 and limited.headers["Retry-After"] == "60"


def test_postgres_constraints_and_competing_registrations(database):
    settings, engine, _ = database
    services = compose(settings)
    try:
        def attempt(_):
            try:
                return services.bus.execute(Register("race@example.org", PASSWORD))
            except EmailTaken:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(attempt, range(2)))
        assert sum(user is not None for user in result) == 1
        with engine.connect() as connection:
            assert connection.scalar(select(func.count()).select_from(users)) == 1
            assert connection.scalar(select(func.count()).select_from(outbox_messages)) == 1
        user = next(user for user in result if user is not None)
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(insert(user_roles).values(user_id=user.id, role_code="OTHER"))
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(update(users).values(version=0))
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(update(users).values(email="UPPER@example.org"))
    finally:
        services.engine.dispose()


def test_concurrent_role_updates_reject_a_stale_version(database):
    settings, engine, _ = database
    services = compose(settings)
    try:
        admin = services.bus.execute(Register("admin@example.org", PASSWORD))
        admin = services.bus.execute(BootstrapAdmin(admin.email))
        buyer = services.bus.execute(Register("buyer@example.org", PASSWORD))
        principal = Principal(admin.id, admin.roles)

        def attempt(role):
            try:
                return services.bus.execute(SetRoles(principal, buyer.id, frozenset({role}), 1))
            except VersionConflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(attempt, (Role.EXPERT, Role.ADMIN)))
        winner, = (user for user in result if user is not None)
        assert winner.version == 2
        with engine.connect() as connection:
            role, = connection.scalars(select(user_roles.c.role_code).where(
                user_roles.c.user_id == buyer.id,
            ))
            assert winner.roles == {Role(role)}
            assert connection.scalar(select(func.count()).select_from(outbox_messages).where(
                outbox_messages.c.aggregate_id == buyer.id,
                outbox_messages.c.event_type == "UserRolesChanged",
            )) == 1
    finally:
        services.engine.dispose()


def test_outbox_transaction_delivery_and_failed_retry(database):
    _, engine, _ = database
    sessions = sessionmaker(engine)
    dispatcher = OutboxDispatcher(sessions)
    unit_of_work = partial(SqlUnitOfWork, sessions)
    bus = MessageBus(unit_of_work, dispatcher)
    committed = []
    attempts = []

    def succeeds(event, session):
        with engine.connect() as other:
            assert other.scalar(select(outbox_messages.c.id).where(outbox_messages.c.id == event.id))
        committed.append(event.id)

    def flaky(event, session):
        attempts.append(event.id)
        session.execute(insert(users).values(
            id=event.aggregate_id, email="effect@example.org", password_hash="fixture",
        ))
        if len(attempts) == 1:
            raise RuntimeError("retry")

    dispatcher.subscribe("Fixture", 1, "first", succeeds)
    dispatcher.subscribe("Fixture", 1, "flaky", flaky)
    event = Event("Fixture", uuid4(), 1, {}, uuid4(), uuid4())

    def fails_before_commit(command, uow):
        uow.add_event(event)
        raise RuntimeError("rollback")

    bus.register(Register, fails_before_commit)
    with pytest.raises(RuntimeError, match="rollback"):
        bus.execute(Register("example@sample.org", PASSWORD))
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(outbox_messages)) == 0
    assert not committed

    with unit_of_work() as uow:
        uow.add_event(event)
        ids = uow.commit()
    dispatcher.deliver_after_commit(ids)
    with engine.begin() as connection:
        assert connection.scalar(select(func.count()).select_from(users)) == 0
        assert connection.scalar(select(outbox_messages.c.attempts)) == 1
        assert connection.scalar(select(func.count()).select_from(handled_messages)) == 1
        connection.execute(update(outbox_messages).values(attempts=5))
    assert not dispatcher.deliver_one(event.id)
    assert dispatcher.retry_failed(event.id)
    assert dispatcher.deliver_one(event.id)
    assert not dispatcher.deliver_one(event.id)
    assert committed == [event.id] and attempts == [event.id, event.id]
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(users)) == 1
        assert connection.scalar(select(func.count()).select_from(handled_messages)) == 2
        assert connection.scalar(select(outbox_messages.c.processed_at)) is not None


def test_migration_round_trip(database):
    _, engine, migration = database
    command.check(migration)
    command.downgrade(migration, "base")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT to_regclass('outbox_messages')")) is None
    with TestClient(create_app(database[0]), base_url="https://testserver") as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 503
    command.upgrade(migration, "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM roles")) == 3
