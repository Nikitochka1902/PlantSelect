"""Seed fictional nursery data in an explicitly selected PostgreSQL demo schema."""

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import re
from secrets import token_urlsafe
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema

from plantselect.bootstrap import Settings, compose
from plantselect.demo_examples import CATEGORY, EXPERT_EMAILS, OFFER_CLASS
from plantselect.infrastructure.database import users
from plantselect.messaging import Command
from plantselect.modules.assessment.application import PublishSet, SubmitAssessment
from plantselect.modules.assessment.schema import assessments, sets
from plantselect.modules.catalog.application import UpdatePlant
from plantselect.modules.catalog.schema import categories, offers, plants
from plantselect.modules.decision.calculation import build_calculation_input, calculate_snapshot
from plantselect.modules.identity.domain import Role, User


DEMO_SCHEMA = "plantselect_demo"
SCHEMA_MARKER = "PlantSelect demo data"
SOURCE = "Учебный набор PlantSelect, версия 1"
OBSERVED_AT = datetime(2026, 12, 15, tzinfo=timezone.utc)
CRITERIA = ("C3", "C5", "C6")


@dataclass(frozen=True)
class SamplePlant:
    cultivar: str
    sku_suffix: str
    price: int
    height: tuple[str, str]
    width: tuple[str, str]
    winter: tuple[int, int]
    bloom_days: tuple[int, int]
    years: tuple[str, str]
    reviews: tuple[tuple[str, str, str], tuple[str, str, str]]
    shade_preferred: bool = True


BASE_SAMPLES = (
    SamplePlant("Limelight", "LIME", 1490, ("1.5", "2.5"), ("1.5", "2.5"), (-32, -26),
                (70, 90), ("2", "3"), (("VG", "MG", "G"), ("VG", "F", "G"))),
    SamplePlant("Polar Bear", "POLAR", 1690, ("1.4", "1.9"), ("1.3", "1.8"), (-34, -28),
                (75, 96), ("2", "3"), (("VG", "F", "VG"), ("G", "MG", "G"))),
    SamplePlant("Phantom", "PHANTOM", 1790, ("1.6", "2.2"), ("1.5", "2.5"), (-33, -27),
                (72, 94), ("2", "3"), (("VG", "G", "G"), ("VG", "MG", "VG")), False),
    SamplePlant("Ilvobo", "BOBO", 1290, ("0.6", "1.0"), ("0.8", "1.3"), (-29, -23),
                (58, 76), ("1", "2"), (("G", "P", "G"), ("MG", "MP", "MG"))),
    SamplePlant("Jane", "LITTLE", 1390, ("0.9", "1.4"), ("0.9", "1.5"), (-31, -25),
                (64, 84), ("1", "2"), (("G", "MP", "G"), ("G", "F", "MG"))),
    SamplePlant("Renhy", "VANILLE", 1590, ("1.3", "1.9"), ("1.2", "1.9"), (-30, -24),
                (67, 87), ("2", "3"), (("VG", "MG", "MG"), ("G", "G", "G")), False),
    SamplePlant("Dvppinky", "PINKY", 1990, ("1.4", "2.1"), ("1.1", "1.8"), (-30, -24),
                (65, 85), ("2", "3"), (("G", "MG", "G"), ("VG", "F", "MG"))),
    SamplePlant("Frenne", "SKYFALL", 2190, ("1.0", "1.4"), ("1.0", "1.4"), (-29, -23),
                (64, 85), ("1", "2"), (("VG", "MG", "G"), ("G", "F", "MG"))),
)

ADDITIONAL_SAMPLES = (
    SamplePlant("Silver Dollar", "SILVER", 2090, ("1.2", "1.8"), ("1.1", "1.7"), (-32, -26),
                (67, 87), ("2", "3"), (("G", "F", "G"), ("G", "MG", "VG"))),
    SamplePlant("White Lady", "WHITE-LADY", 2290, ("1.5", "2.2"), ("1.4", "2.1"), (-31, -25),
                (62, 82), ("2", "3"), (("VG", "MG", "G"), ("G", "F", "MG")), False),
    SamplePlant("Wim's Red", "WIMS-RED", 2490, ("1.4", "2.0"), ("1.3", "1.9"), (-30, -24),
                (72, 94), ("2", "3"), (("VG", "MG", "G"), ("VG", "G", "MG")), False),
    SamplePlant("Bulk", "EARLY-SENSATION", 2390, ("1.2", "1.8"), ("1.1", "1.7"), (-33, -27),
                (74, 98), ("1", "2"), (("G", "F", "VG"), ("VG", "MG", "G"))),
    SamplePlant("Piihpi", "BABY-LACE", 2190, ("0.7", "1.1"), ("0.7", "1.1"), (-30, -24),
                (60, 82), ("1", "2"), (("G", "MP", "MG"), ("MG", "MP", "G"))),
    SamplePlant("Hpopr013", "CANDLELIGHT", 2690, ("0.9", "1.5"), ("0.9", "1.5"), (-31, -25),
                (68, 91), ("1", "2"), (("VG", "F", "G"), ("G", "MG", "G")), False),
    SamplePlant("Vlasveld 02", "CONFETTI", 2590, ("0.8", "1.3"), ("0.8", "1.3"), (-29, -23),
                (60, 81), ("1", "2"), (("G", "F", "MG"), ("VG", "MP", "G"))),
    SamplePlant("Rendia", "DIAMANT-ROUGE", 2890, ("1.2", "1.7"), ("1.1", "1.6"), (-31, -25),
                (72, 95), ("1", "2"), (("VG", "MG", "G"), ("VG", "F", "MG")), False),
    SamplePlant("Smhpfl", "FIRE-LIGHT", 3190, ("1.6", "2.4"), ("1.5", "2.3"), (-34, -28),
                (75, 100), ("2", "3"), (("VG", "G", "VG"), ("G", "MG", "G")), False),
    SamplePlant("Renxolor", "PASTELGREEN", 2990, ("0.8", "1.3"), ("0.8", "1.3"), (-30, -24),
                (64, 86), ("1", "2"), (("VG", "F", "G"), ("VG", "MG", "MG"))),
    SamplePlant("Rensun", "SUNDAE-FRAISE", 2790, ("0.9", "1.4"), ("0.8", "1.4"), (-30, -24),
                (67, 88), ("1", "2"), (("G", "MP", "MG"), ("VG", "F", "G"))),
    SamplePlant("Rou201406", "GRAFFITI", 3090, ("0.9", "1.4"), ("0.8", "1.3"), (-31, -25),
                (70, 92), ("1", "2"), (("VG", "F", "G"), ("G", "F", "VG"))),
)
SAMPLES = BASE_SAMPLES + ADDITIONAL_SAMPLES


class DemoDataError(RuntimeError):
    pass


def scoped_demo_url(database_url, schema=DEMO_SCHEMA):
    if not re.fullmatch(r"plantselect_demo(?:_[a-z0-9]{1,32})?", schema):
        raise DemoDataError("Use a dedicated plantselect_demo schema")
    url = make_url(database_url)
    if url.drivername != "postgresql+psycopg":
        raise DemoDataError("Use a postgresql+psycopg URL")
    return url.update_query_dict({"options": f"-csearch_path={schema}"})


def _create_or_verify_schema(connection, schema):
    existing = connection.execute(text(
        "SELECT pg_catalog.obj_description(oid, 'pg_namespace') "
        "FROM pg_catalog.pg_namespace WHERE nspname = :schema"
    ), {"schema": schema}).one_or_none()
    if existing is None:
        connection.execute(CreateSchema(schema))
        # The schema name has already been validated by scoped_demo_url.
        connection.execute(text(f"""COMMENT ON SCHEMA "{schema}" IS '{SCHEMA_MARKER}'"""))
    elif existing[0] != SCHEMA_MARKER:
        raise DemoDataError("The target schema already exists and was not created by the demo loader")


def demo_request(set_id):
    return {
        "mode": "RESEARCH", "setId": str(set_id), "offerClass": OFFER_CLASS, "v": "0.5",
        "inline": {
            "winterMin": "-20", "lightCode": "PARTIAL_SHADE",
            "soilCode": "LOAM", "ph": "6.0", "moistureCode": "NORMAL",
        },
        "overrides": {
            "settings": {
                "maxBudget": "2000", "requireWinter": True,
                "requireAvailable": True, "desiredWidth": ["0.8", "2.0"],
            },
            "weights": {"C1": "H", "C3": "VH", "C5": "MH"},
        },
    }


def _plant_details(sample):
    light = ["SUN", "PARTIAL_SHADE"]
    return {
        "characteristics": {
            "source": SOURCE, "observed_at": OBSERVED_AT,
            "height_min": Decimal(sample.height[0]), "height_max": Decimal(sample.height[1]),
            "width_min": Decimal(sample.width[0]), "width_max": Decimal(sample.width[1]),
            "winter_low": sample.winter[0], "winter_high": sample.winter[1],
            "bloom_days_low": sample.bloom_days[0], "bloom_days_high": sample.bloom_days[1],
            "effect_years_low": Decimal(sample.years[0]), "effect_years_high": Decimal(sample.years[1]),
            "site_constraints": {
                "light_preferred": light if sample.shade_preferred else ["SUN"],
                "light_allowed": light,
                "soil_preferred": ["LOAM"], "soil_allowed": ["LOAM", "CLAY", "SAND"],
                "moisture_preferred": ["NORMAL"], "moisture_allowed": ["NORMAL", "WET"],
                "ph_preferred": [5.5, 6.5], "ph_allowed": [4.5, 7.5],
                "purposes": ["SPECIMEN", "BORDER"],
            },
        },
        "offers": [{
            "sku": f"DEMO-{sample.sku_suffix}", "class_code": OFFER_CLASS,
            "container_l": 3, "age_group": "Y2", "price": sample.price,
            "available": True, "observed_at": OBSERVED_AT, "source": SOURCE,
        }],
    }


def _untouched_sample_plants(uow, category, samples):
    selected = dict(uow.session.execute(
        select(plants.c.cultivar, plants.c.id).where(
            plants.c.category_id == category,
            plants.c.status == "ACTIVE",
            plants.c.version == 1,
            plants.c.cultivar.in_([sample.cultivar for sample in samples]),
        )
    ).all())
    return [(sample, selected[sample.cultivar]) for sample in samples if sample.cultivar in selected]


def _add_sample_details(services, uow, setup, set_id, experts, selected):
    criteria = {row["code"]: row for row in uow.assessments.set_criteria(set_id)}
    existing_assessments = set(uow.session.execute(select(
        assessments.c.plant_id, assessments.c.expert_id, assessments.c.criterion_id,
    ).where(
        assessments.c.set_id == set_id,
        assessments.c.plant_id.in_([plant_id for _, plant_id in selected]),
    )).all())
    for sample, plant_id in selected:
        services.catalog.update_plant(UpdatePlant(
            plant_id, 1, _plant_details(sample), correlation_id=setup.correlation_id,
        ), uow)
        for expert, review in zip(experts, sample.reviews, strict=True):
            for code, term in zip(CRITERIA, review, strict=True):
                criterion = criteria[code]
                if (plant_id, expert.id, criterion["id"]) in existing_assessments:
                    continue
                services.assessments.submit(SubmitAssessment(
                    expert.id, set_id, plant_id, criterion["id"],
                    criterion["assessment_scale_id"], term, SOURCE,
                    "Вымышленная экспертная оценка для демонстрации.",
                    correlation_id=setup.correlation_id,
                ), uow)


def _seed(services):
    with services.bus.unit_of_work() as uow:
        category = uow.session.scalar(select(categories.c.id).where(categories.c.code == CATEGORY))
        if category is None:
            raise DemoDataError("The catalogue migration has not created the hydrangea category")
        current = uow.assessments.sets(category, "DEMO", None, 1)
        experts = [uow.identity.by_email(email) for email in EXPERT_EMAILS]
        setup = Command()
        existing = current and all(experts) and (
            uow.assessments.active_experts(panel_id=current[0]["panel_id"]) == {expert.id for expert in experts}
        )
        if existing:
            set_id = current[0]["id"]
            selected = _untouched_sample_plants(uow, category, ADDITIONAL_SAMPLES)
            if not selected:
                return set_id, False
        else:
            for table in (users, offers, sets):
                if uow.session.scalar(select(table.c.id).limit(1)) is not None:
                    raise DemoDataError("Use an empty dedicated demo schema for initial seeding")
            selected = _untouched_sample_plants(uow, category, SAMPLES)
            if len(selected) != len(SAMPLES):
                raise DemoDataError("The demo requires the original seeded cultivars")
            experts = []
            for email in EXPERT_EMAILS:
                expert = User(
                    uuid4(), email, services.identity.passwords.hash(token_urlsafe(32)),
                    frozenset({Role.EXPERT}), True, 1,
                )
                uow.identity.add(expert)
                services.identity._emit(uow, setup, "UserRegistered", expert)
                experts.append(expert)
            published = services.assessments.publish_set(PublishSet(
                category, "DEMO", frozenset(expert.id for expert in experts), correlation_id=setup.correlation_id,
            ), uow)
            set_id = published["id"]

        _add_sample_details(services, uow, setup, set_id, experts, selected)
        event_ids = uow.commit()
    services.dispatcher.deliver_after_commit(event_ids)
    return set_id, not existing


def _example(services, set_id):
    request = demo_request(set_id)
    with services.recommendations.snapshot_unit_of_work() as uow:
        inputs = build_calculation_input(
            uow, set_id=set_id, mode=request["mode"], offer_class=request["offerClass"],
            conditions=request["inline"], **request["overrides"], strategy=Decimal(request["v"]),
        )
    result, trace = calculate_snapshot(inputs)
    sample_catalog = _example_catalog(inputs)
    return {
        "request": request,
        "outcome": result["outcome"],
        "ranking": result["ranking"],
        "compromise": result["compromise"],
        "excluded": result["excluded"],
        "checks": trace["checks"],
        "weights": trace["weights"],
        "trace": trace,
        "catalog": sample_catalog,
        "catalogStats": {
            "cultivars": len(inputs["catalogEvidence"]),
            "demoOffers": len(sample_catalog),
            "eligible": len(result["ranking"]),
            "excluded": len(result["excluded"]),
        },
        "sensitivity": {
            "strategy": [_example_variant(inputs, v=v) for v in ("0", "0.5", "1")],
            "priceWeight": [_example_variant(inputs, price_weight=term) for term in ("L", "H", "VH")],
        },
    }


def _example_catalog(inputs):
    by_cultivar = {plant["cultivar"]: plant for plant in inputs["catalogEvidence"]}
    catalog = []
    for sample in SAMPLES:
        plant = by_cultivar.get(sample.cultivar)
        if plant is None:
            continue
        offer = next((offer for offer in plant["offers"] if offer["sku"] == f"DEMO-{sample.sku_suffix}"), None)
        if offer is None:
            continue
        traits = plant["characteristics"] or {}
        catalog.append({
            "id": plant["id"], "cultivar": sample.cultivar,
            "label": plant["trade_name"] or plant["cultivar"], "price": offer["price"],
            "available": offer["available"], "offerClass": offer["class_code"],
            "containerL": offer["container_l"], "ageGroup": offer["age_group"],
            "height": [traits.get("height_min"), traits.get("height_max")],
            "width": [traits.get("width_min"), traits.get("width_max")],
            "winter": [traits.get("winter_low"), traits.get("winter_high")],
            "bloomDays": [traits.get("bloom_days_low"), traits.get("bloom_days_high")],
        })
    return catalog


def _example_variant(inputs, *, v=None, price_weight=None):
    variant = dict(inputs)
    if v is not None:
        variant["v"] = v
    if price_weight is not None:
        weight = inputs["scaleValues"]["weight"][price_weight]
        variant["criteria"] = [
            dict(criterion, weightTerm=price_weight, weight=weight) if criterion["code"] == "C1" else criterion
            for criterion in inputs["criteria"]
        ]
    result, _ = calculate_snapshot(variant)
    return {
        "v": variant["v"], "c1Weight": price_weight or inputs["weightTerms"]["C1"],
        "ranking": [
            {key: row[key] for key in ("plantId", "plantLabel", "rankQ", "q")} for row in result["ranking"]
        ],
        "compromise": result["compromise"],
    }


def provision_demo(database_url, *, schema=DEMO_SCHEMA):
    target = scoped_demo_url(database_url, schema)
    control = create_engine(database_url, poolclass=NullPool, hide_parameters=True)
    scoped = create_engine(target, poolclass=NullPool, hide_parameters=True)
    try:
        # Keep the physical control connection open to serialize concurrent CLI invocations.
        with control.connect() as lock:
            lock.execute(text("SELECT pg_advisory_lock(hashtext(:name))"), {"name": f"plantselect:{schema}"})
            _create_or_verify_schema(lock, schema)
            lock.commit()
            with scoped.connect() as connection:
                if connection.scalar(text("SELECT current_schema()")) != schema:
                    raise DemoDataError("Cannot verify the isolated demo schema")
            migration = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
            migration.attributes["database_url"] = target
            command.upgrade(migration, "head")
            services = compose(Settings(target))
            try:
                set_id, created = _seed(services)
                return {"schema": schema, "created": created, "provenance": "DEMO", **_example(services, set_id)}
            finally:
                services.engine.dispose()
    finally:
        scoped.dispose()
        control.dispose()


def main():
    parser = argparse.ArgumentParser(description="Provision PlantSelect demo data in an isolated PostgreSQL schema")
    parser.add_argument("--schema", default=DEMO_SCHEMA)
    args = parser.parse_args()
    database_url = os.getenv("PLANTSELECT_DEMO_DATABASE_URL")
    if not database_url:
        parser.error("Set PLANTSELECT_DEMO_DATABASE_URL explicitly")
    try:
        result = provision_demo(database_url, schema=args.schema)
    except DemoDataError as error:
        parser.error(str(error))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
