from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.schema import CreateSchema, DropSchema

from plantselect.bootstrap import Settings, create_app
from plantselect.demo_data import DemoDataError, SOURCE, provision_demo, scoped_demo_url
from plantselect.infrastructure.database import users
from plantselect.modules.assessment.schema import revisions, sets
from plantselect.modules.catalog.schema import characteristics, offers


DATABASE_URL = "postgresql+psycopg://user:password@localhost/plantselect"


@pytest.mark.parametrize("schema", ("public", "plantselect_test", "plantselect_demo; DROP SCHEMA public"))
def test_loader_accepts_only_demo_schema_names(schema):
    with pytest.raises(DemoDataError, match="dedicated"):
        scoped_demo_url(DATABASE_URL, schema)


def test_demo_loader_refuses_an_existing_unmarked_schema(database):
    settings, engine, _ = database
    schema = f"plantselect_demo_{uuid4().hex}"
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    try:
        with pytest.raises(DemoDataError, match="was not created by the demo loader"):
            provision_demo(settings.database_url, schema=schema)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT to_regclass(:relation)"), {
                "relation": f"{schema}.alembic_version",
            }) is None
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))


def test_demo_loader_is_idempotent_and_recommendation_is_usable(database):
    settings, normal_engine, _ = database
    schema = f"plantselect_demo_{uuid4().hex}"
    scoped = scoped_demo_url(settings.database_url, schema)
    demo_engine = create_engine(scoped)
    try:
        first = provision_demo(settings.database_url, schema=schema)
        repeated = provision_demo(settings.database_url, schema=schema)
        assert first["created"] is True
        assert repeated == {**first, "created": False}
        assert first["catalogStats"] == {"cultivars": 36, "demoOffers": 8, "eligible": 7, "excluded": 29}
        assert [row["plantLabel"] for row in first["ranking"]] == [
            "Polar Bear", "Little Lime", "Limelight", "Phantom", "Vanille Fraise", "Bobo", "Pinky-Winky",
        ]
        assert first["compromise"] == [row["plantId"] for row in first["ranking"][:3]]
        assert len(first["trace"]["matrix"]) == 70
        assert first["sensitivity"]["strategy"][1]["compromise"] == first["compromise"]
        assert first["sensitivity"]["priceWeight"][1]["compromise"] == first["compromise"]

        with normal_engine.connect() as connection:
            for table in (users, offers, sets, revisions):
                assert connection.scalar(select(func.count()).select_from(table)) == 0
            assert connection.scalar(select(func.count()).select_from(characteristics).where(
                characteristics.c.source == SOURCE,
            )) == 0
        with demo_engine.connect() as connection:
            assert connection.scalars(select(sets.c.provenance)).all() == ["DEMO"]
            assert connection.scalars(select(revisions.c.provenance)).all() == ["DEMO"] * 48
            assert connection.scalars(select(revisions.c.source)).all() == [SOURCE] * 48
            assert connection.scalars(select(offers.c.source)).all() == [SOURCE] * 8
            assert connection.scalar(select(func.count()).select_from(users)) == 2

        app = create_app(Settings(scoped.render_as_string(hide_password=False)))
        with TestClient(app, base_url="https://testserver") as client:
            response = client.post("/api/v1/recommendations", json=first["request"])
            assert response.status_code == 201, response.text
            result = response.json()
            assert result["ranking"] == first["ranking"]
            assert result["compromise"] == first["compromise"]
            assert result["provenance"] == "DEMO"
            skyfall = next(row for row in result["excluded"] if row["plantLabel"] == "Skyfall")
            assert skyfall["reasons"] == [{"code": "ABOVE_BUDGET"}]
    finally:
        demo_engine.dispose()
        with normal_engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True, if_exists=True))
