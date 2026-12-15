import os
from pathlib import Path
from uuid import uuid4

import pytest


PROJECT = Path(__file__).resolve().parents[2]


@pytest.fixture
def database():
    raw = os.getenv("PLANTSELECT_TEST_DATABASE_URL")
    if not raw:
        pytest.skip("Set PLANTSELECT_TEST_DATABASE_URL for PostgreSQL integration tests")
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from plantselect.bootstrap import Settings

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
