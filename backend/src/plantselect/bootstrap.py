import argparse
import asyncio
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import partial
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException

from plantselect.api.assessment import router as assessment_router
from plantselect.api.catalog import router as catalog_router
from plantselect.api.garden import router as garden_router
from plantselect.api.identity import LoginLimiter, router
from plantselect.api.recommendations import router as recommendation_router
from plantselect.infrastructure.transactions import OutboxDispatcher, SqlUnitOfWork
from plantselect.messaging import MessageBus
from plantselect.modules.assessment.application import (
    AssessmentService, PublishScale, PublishSet, ReviseAssessment, SubmitAssessment,
)
from plantselect.modules.catalog.application import AddPlant, CatalogService, SaveCategory, UpdatePlant
from plantselect.modules.catalog.domain import CatalogError
from plantselect.modules.decision.application import CalculateRecommendation, RecommendationService, RerunRecommendation
from plantselect.modules.decision.lifecycle import DecisionError
from plantselect.modules.garden.application import GardenService, SaveGardenProfile, SavePreferenceProfile
from plantselect.modules.garden.domain import GardenError
from plantselect.modules.identity.application import (
    BootstrapAdmin, IdentityService, Login, Logout, Register, SetRoles,
)
from plantselect.modules.identity.domain import IdentityError
from plantselect.modules.identity.infrastructure import Argon2Passwords


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Settings:
    database_url: str
    secure_cookies: bool = True

    @classmethod
    def from_env(cls):
        return cls(
            os.environ["PLANTSELECT_DATABASE_URL"],
            secure_cookies=os.environ.get("PLANTSELECT_INSECURE_COOKIES") != "1",
        )


@dataclass(frozen=True)
class Services:
    engine: Engine
    bus: MessageBus
    identity: IdentityService
    dispatcher: OutboxDispatcher
    catalog: CatalogService
    assessments: AssessmentService
    garden: GardenService
    recommendations: RecommendationService


def compose(settings):
    engine = create_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)
    if engine.dialect.name != "postgresql":
        engine.dispose()
        raise ValueError("PlantSelect requires PostgreSQL")
    sessions = sessionmaker(engine)
    unit_of_work = partial(SqlUnitOfWork, sessions)
    identity = IdentityService(unit_of_work, Argon2Passwords())
    catalog = CatalogService(unit_of_work)
    assessments = AssessmentService(unit_of_work)
    garden = GardenService(unit_of_work)
    read_engine = engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True)
    snapshot_unit_of_work = partial(SqlUnitOfWork, sessionmaker(read_engine))
    recommendations = RecommendationService(unit_of_work, snapshot_unit_of_work)
    dispatcher = OutboxDispatcher(sessions)
    bus = MessageBus(unit_of_work, dispatcher)
    for command, handler in (
        (Register, identity.register), (Login, identity.login),
        (Logout, identity.logout), (SetRoles, identity.set_roles),
        (BootstrapAdmin, identity.bootstrap_admin),
        (AddPlant, catalog.add_plant), (UpdatePlant, catalog.update_plant),
        (SaveCategory, catalog.save_category), (PublishSet, assessments.publish_set),
        (PublishScale, assessments.publish_scale),
        (SubmitAssessment, assessments.submit), (ReviseAssessment, assessments.revise),
        (SaveGardenProfile, garden.save_garden), (SavePreferenceProfile, garden.save_preference),
        (CalculateRecommendation, recommendations.calculate), (RerunRecommendation, recommendations.rerun),
    ):
        bus.register(command, handler)
    return Services(engine, bus, identity, dispatcher, catalog, assessments, garden, recommendations)


async def purge_guest_results(recommendations, stop):
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except TimeoutError:
            try:
                await asyncio.to_thread(recommendations.purge_expired)
            except SQLAlchemyError:
                logger.warning("Guest recommendation cleanup deferred")


async def poll_outbox(dispatcher, stop):
    while not stop.is_set():
        try:
            for _ in range(50):
                if stop.is_set() or not await asyncio.to_thread(dispatcher.deliver_one):
                    break
        except SQLAlchemyError:
            logger.warning("Outbox polling deferred: database operation failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=1)
        except TimeoutError:
            pass


def problem(status, code, detail, *, fields=(), headers=None):
    return JSONResponse(
        status_code=status, media_type="application/problem+json", headers=headers,
        content={"status": status, "code": code, "detail": detail,
                 "fieldErrors": list(fields), "traceId": str(uuid4())},
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    services = compose(settings)

    @asynccontextmanager
    async def lifespan(app):
        stop = asyncio.Event()
        worker = asyncio.create_task(poll_outbox(services.dispatcher, stop))
        cleanup = asyncio.create_task(purge_guest_results(services.recommendations, stop))
        try:
            yield
        finally:
            stop.set()
            try:
                await asyncio.gather(worker, cleanup)
            finally:
                services.engine.dispose()

    app = FastAPI(title="PlantSelect API", version="0.5.0", lifespan=lifespan)
    app.state.bus = services.bus
    app.state.identity = services.identity
    app.state.secure_cookies = settings.secure_cookies
    app.state.auth_limiter = LoginLimiter()
    app.state.catalog = services.catalog
    app.state.assessments = services.assessments
    app.include_router(router)
    app.include_router(catalog_router)
    app.include_router(assessment_router)
    app.state.garden = services.garden
    app.state.recommendations = services.recommendations
    app.include_router(garden_router)
    app.include_router(recommendation_router)

    @app.get("/health/live")
    def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready():
        with services.engine.connect() as connection:
            connection.execute(text("SELECT 1 FROM outbox_messages LIMIT 1"))
        return {"status": "ok"}

    @app.exception_handler(DecisionError)
    @app.exception_handler(GardenError)
    @app.exception_handler(CatalogError)
    @app.exception_handler(IdentityError)
    async def domain_error(_: Request, error: IdentityError | CatalogError | DecisionError | GardenError):
        headers = {"Retry-After": "60"} if error.status == 429 else None
        return problem(error.status, error.code, str(error), headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, error: RequestValidationError):
        fields = [
            {"field": ".".join(map(str, issue["loc"])), "code": issue["type"]}
            for issue in error.errors()
        ]
        return problem(422, "VALIDATION_ERROR", "Invalid request", fields=fields)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException):
        return problem(error.status_code, "HTTP_ERROR", str(error.detail), headers=error.headers)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_: Request, error: SQLAlchemyError):
        logger.error("Database operation failed: %s", type(error).__name__)
        return problem(503, "DATABASE_UNAVAILABLE", "Database operation failed")

    return app


def main():
    parser = argparse.ArgumentParser(description="PlantSelect server administration")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("grant-admin").add_argument("email")
    commands.add_parser("retry-event").add_argument("event_id", type=UUID)
    args = parser.parse_args()
    services = compose(Settings.from_env())
    try:
        if args.command == "grant-admin":
            services.bus.execute(BootstrapAdmin(args.email.strip().lower()))
            print("Administrator role granted")
        elif services.dispatcher.retry_failed(args.event_id):
            print("Event scheduled for retry")
        else:
            parser.exit(1, "Failed event not found\n")
    except IdentityError as exc:
        parser.exit(1, f"{exc}\n")
    finally:
        services.engine.dispose()


if __name__ == "__main__":
    main()
