from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.schema import CreateSchema, DropSchema

from plantselect.bootstrap import Settings, create_app
from plantselect import demo_data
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
        assert first["catalogStats"] == {"cultivars": 36, "demoOffers": 20, "eligible": 7, "excluded": 29}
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
            assert connection.scalars(select(revisions.c.provenance)).all() == ["DEMO"] * 120
            assert connection.scalars(select(revisions.c.source)).all() == [SOURCE] * 120
            assert connection.scalars(select(offers.c.source)).all() == [SOURCE] * 20
            assert connection.scalar(select(func.count(func.distinct(offers.c.plant_id)))) == 20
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

            settings = first["request"]["overrides"]["settings"]
            settings["maxBudget"] = "3200"
            larger_budget = client.post("/api/v1/recommendations", json=first["request"])
            assert larger_budget.status_code == 201, larger_budget.text
            assert len(larger_budget.json()["ranking"]) == 20
    finally:
        demo_engine.dispose()
        with normal_engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True, if_exists=True))


def test_existing_demo_database_gets_new_samples_without_replacing_saved_data(database, monkeypatch):
    settings, normal_engine, _ = database
    schema = f"plantselect_demo_{uuid4().hex}"
    scoped = scoped_demo_url(settings.database_url, schema)
    demo_engine = create_engine(scoped)
    try:
        with monkeypatch.context() as legacy:
            legacy.setattr(demo_data, "SAMPLES", demo_data.BASE_SAMPLES)
            first = provision_demo(settings.database_url, schema=schema)
        assert first["catalogStats"]["demoOffers"] == 8

        with demo_engine.begin() as connection:
            connection.execute(update(offers).where(offers.c.sku == "DEMO-SKYFALL").values(price=2250))
            original_offers = {row.sku: (row.id, row.price) for row in connection.execute(select(offers))}
            original_revisions = set(connection.execute(select(revisions)).all())
            original_users = set(connection.scalars(select(users.c.id)))

        app = create_app(Settings(scoped.render_as_string(hide_password=False)))
        with TestClient(app, base_url="https://testserver") as client:
            saved = client.post("/api/v1/recommendations", json=first["request"])
            assert saved.status_code == 201, saved.text
            original_run = saved.json()
            headers = {"X-Recommendation-Token": saved.headers["X-Recommendation-Token"]}
            url = f"/api/v1/recommendations/{original_run['id']}"
            original_trace = client.get(f"{url}/trace", headers=headers).json()

            upgraded = provision_demo(settings.database_url, schema=schema)
            assert upgraded["created"] is False
            assert upgraded["request"]["setId"] == first["request"]["setId"]
            assert upgraded["catalogStats"]["demoOffers"] == 20
            assert provision_demo(settings.database_url, schema=schema) == upgraded
            assert client.get(url, headers=headers).json() == original_run
            assert client.get(f"{url}/trace", headers=headers).json() == original_trace

        with demo_engine.connect() as connection:
            saved_offers = {row.sku: (row.id, row.price) for row in connection.execute(select(offers))}
            assert {sku: saved_offers[sku] for sku in original_offers} == original_offers
            assert len(saved_offers) == 20
            assert original_revisions <= set(connection.execute(select(revisions)).all())
            assert original_users == set(connection.scalars(select(users.c.id)))
    finally:
        demo_engine.dispose()
        with normal_engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True, if_exists=True))
