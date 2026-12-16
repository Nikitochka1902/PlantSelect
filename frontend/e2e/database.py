"""Prepare and remove the private PostgreSQL schema used by browser tests."""

import argparse
import json
import os
import re
from secrets import token_urlsafe

from sqlalchemy import create_engine, text, update
from sqlalchemy.schema import DropSchema

from plantselect.demo_data import EXPERT_EMAILS, SCHEMA_MARKER, provision_demo, scoped_demo_url
from plantselect.infrastructure.database import users
from plantselect.modules.identity.infrastructure import Argon2Passwords


TEST_MARKER = "PlantSelect browser test data"


def describe_schema(connection, schema):
    return connection.execute(text(
        "SELECT pg_catalog.obj_description(oid, 'pg_namespace') "
        "FROM pg_catalog.pg_namespace WHERE nspname = :schema"
    ), {"schema": schema}).one_or_none()


def remove_schema(database_url, schema, markers):
    engine = create_engine(database_url, hide_parameters=True)
    try:
        with engine.begin() as connection:
            found = describe_schema(connection, schema)
            if found is not None and found[0] in markers:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        engine.dispose()


def prepare_database(database_url, schema):
    # Refuse to alter a schema that predates this test run.
    engine = create_engine(database_url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            if describe_schema(connection, schema) is not None:
                raise RuntimeError("The browser test schema already exists")
    finally:
        engine.dispose()

    try:
        seed = provision_demo(database_url, schema=schema)
        if not seed["created"]:
            raise RuntimeError("Expected a newly populated browser test schema")
        connection_url = scoped_demo_url(database_url, schema)
        scoped = create_engine(connection_url, hide_parameters=True)
        expert_email = EXPERT_EMAILS[0]
        expert_password = token_urlsafe(24)
        try:
            with scoped.begin() as connection:
                match = connection.execute(update(users).where(users.c.email == expert_email).values(
                    password_hash=Argon2Passwords().hash(expert_password)
                ))
                if match.rowcount != 1:
                    raise RuntimeError("Expected one seeded expert")
                # The schema name is restricted to the generated pattern in main.
                connection.execute(text(f"""COMMENT ON SCHEMA "{schema}" IS '{TEST_MARKER}'"""))
        finally:
            scoped.dispose()
        return {
            "databaseUrl": connection_url.render_as_string(hide_password=False),
            "expertEmail": expert_email,
            "expertPassword": expert_password,
        }
    except Exception:
        remove_schema(database_url, schema, {TEST_MARKER, SCHEMA_MARKER})
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "remove"))
    parser.add_argument("schema")
    args = parser.parse_args()
    if not re.fullmatch(r"plantselect_demo_e2e[0-9a-f]{29}", args.schema):
        parser.error("Expected a dedicated generated browser test schema")
    database_url = os.environ.get("PLANTSELECT_TEST_DATABASE_URL")
    if not database_url:
        parser.error("Set PLANTSELECT_TEST_DATABASE_URL")
    if args.action == "prepare":
        print(json.dumps(prepare_database(database_url, args.schema)))
    else:
        remove_schema(database_url, args.schema, {TEST_MARKER})


if __name__ == "__main__":
    main()
