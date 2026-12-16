from datetime import datetime
from decimal import Decimal
from hmac import compare_digest
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import Field, SkipValidation, ValidationError, model_validator

from plantselect.api.catalog import Name, Schema, require_role
from plantselect.api.garden import GardenConditions, PreferenceOverrides, WeightTerms, read_buyer, write_buyer
from plantselect.api.identity import COOKIE, authenticated
from plantselect.modules.decision.application import CalculateRecommendation, RerunRecommendation
from plantselect.modules.decision.lifecycle import DecisionOutput, Mode, Outcome, RerunSource
from plantselect.modules.identity.application import csrf_token
from plantselect.modules.identity.domain import Forbidden, InvalidCredentials, Role, User


router = APIRouter(prefix="/api/v1")
TOKEN_HEADER = "X-Recommendation-Token"
GuestToken = Annotated[str | None, Header(alias=TOKEN_HEADER, min_length=1, max_length=128)]
RequestKey = Annotated[
    str | None, Header(alias="Idempotency-Key", max_length=128, pattern=r"^[!-~]{1,128}$"),
]
Strategy = Annotated[Decimal, Field(ge=0, le=1, max_digits=16)]


class DecisionOverrides(Schema):
    settings: PreferenceOverrides = Field(default_factory=PreferenceOverrides)
    weights: WeightTerms = Field(default_factory=dict)


class ExampleRead(Schema):
    id: str
    title: str
    description: str
    set_id: UUID
    offer_class: Name
    conditions: GardenConditions
    settings: PreferenceOverrides
    weights: WeightTerms
    v: Strategy


class ExampleList(Schema):
    items: list[ExampleRead]


class RecommendationRequest(Schema):
    mode: Mode
    set_id: UUID
    offer_class: Name | None = None
    garden_id: UUID | None = None
    inline: GardenConditions | None = None
    preference_id: UUID | None = None
    overrides: DecisionOverrides | None = None
    v: Strategy | None = None

    @model_validator(mode="after")
    def validate_profile_source(self):
        if self.inline is not None and (self.garden_id is not None or self.preference_id is not None):
            raise ValueError("Inline conditions and a saved profile are mutually exclusive")
        if self.inline is None and self.garden_id is None and self.preference_id is None:
            raise ValueError("Provide inline conditions, a garden or a preference profile")
        return self

    def request_document(self):
        data = self.model_dump(mode="json", by_alias=True, exclude_none=True, exclude_unset=True)
        if self.overrides and self.overrides.settings.model_fields_set:
            # Explicit null clears a saved optional value.
            data["overrides"]["settings"] = self.overrides.settings.model_dump(mode="json", exclude_unset=True)
        return data


class DecisionHistoryItem(Schema):
    id: UUID
    started_at: datetime
    outcome: Outcome
    provenance: Literal["REAL", "DEMO"]
    set_id: UUID
    replayed_from: UUID | None
    replay_source: RerunSource | None


class DecisionHistory(Schema):
    items: list[DecisionHistoryItem]
    next_cursor: UUID | None


class RankedPlant(Schema):
    plant_id: UUID
    plant_label: str
    offer: dict
    rank_s: int
    rank_r: int
    rank_q: int
    s: str
    r: str
    q: str


class RecommendationRead(DecisionHistoryItem):
    mode: Mode
    expires_at: datetime | None
    ranking: list[RankedPlant]
    compromise: list[UUID]
    excluded: list[dict]
    trace_available: bool


class TraceCell(Schema):
    plant_id: UUID
    criterion: str
    aggregated: tuple[str, str, str, str]
    crisp: str
    loss: str
    diagnostics: dict | None = None


class TraceRead(Schema):
    id: UUID
    mode: Mode
    set_id: UUID
    provenance: Literal["REAL", "DEMO"]
    engine_version: str
    rules_version: int
    snapshot_version: int
    snapshot_hash: str
    config: dict
    v: str
    offer_class: str
    weights: dict[str, str]
    weight_terms: list[str]
    criteria: list[dict]
    disabled_criteria: list[dict]
    matrix: list[TraceCell]
    extrema: dict
    checks: dict
    rankings: dict
    warnings: list[str]
    excluded: list[dict]


class SensitivityScenario(Schema):
    v: Strategy | None = None
    weights: WeightTerms = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_changes(self):
        if self.v is None and not self.weights:
            raise ValueError("A scenario must supply v or weights")
        return self


class SensitivityBody(Schema):
    # Validate scenarios individually so one bad edit does not hide the rest of the comparison.
    scenarios: Annotated[list[SkipValidation[SensitivityScenario]], Field(min_length=1, max_length=50)]


class SensitivityResult(Schema):
    index: int
    v: str
    weights: dict[str, str | int]
    ranking: list[RankedPlant]
    compromise: list[UUID]


class SensitivityErrorDetail(Schema):
    code: str
    detail: str
    field_errors: list[dict[str, str]]


class SensitivityError(Schema):
    index: int
    error: SensitivityErrorDetail


class SensitivityRead(Schema):
    id: UUID
    snapshot_hash: str
    scenarios: list[SensitivityResult | SensitivityError]


class RerunBody(Schema):
    source: RerunSource


def _optional_user(request: Request):
    token = request.cookies.get(COOKIE)
    if token is None:
        return None
    try:
        return request.app.state.identity.current_user(token)
    except InvalidCredentials:
        return None


def _created(response: Response, decision: DecisionOutput) -> dict:
    response.status_code = 201 if decision.created else 200
    if decision.guest_token is not None:
        response.headers[TOKEN_HEADER] = decision.guest_token
    response.headers["Cache-Control"] = "no-store"
    return decision.recommendation


@router.get("/criteria/examples", response_model_exclude_unset=True)
def examples(request: Request) -> ExampleList:
    return ExampleList.model_validate({"items": request.app.state.recommendations.examples()})


@router.post(
    "/recommendations", status_code=201, response_model=RecommendationRead,
    responses={200: {"description": "Idempotent replay", "model": RecommendationRead}},
)
def calculate(
    body: RecommendationRequest, request: Request, response: Response,
    key: RequestKey = None,
    supplied_csrf: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> dict:
    session = request.cookies.get(COOKIE)
    owner_id = None
    if session is not None:
        user = require_role(request.app.state.identity.current_user(session), Role.BUYER)
        if not supplied_csrf or not compare_digest(supplied_csrf.encode(), csrf_token(session).encode()):
            raise Forbidden("Invalid CSRF token")
        owner_id = user.id
    decision = request.app.state.bus.execute(CalculateRecommendation(owner_id, body.request_document(), key))
    return _created(response, decision)


@router.get("/recommendations", response_model=DecisionHistory)
def history(
    request: Request, response: Response, user: Annotated[User, Depends(read_buyer)],
    cursor: UUID | None = None, outcome: Outcome | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.recommendations.history(user.id, cursor, outcome, limit)


@router.get("/admin/recommendations/statistics")
def statistics(request: Request, user: Annotated[User, Depends(authenticated)]) -> dict:
    require_role(user, Role.ADMIN)
    return request.app.state.recommendations.statistics()


@router.get("/recommendations/{recommendation_id}", response_model=RecommendationRead)
def recommendation(
    recommendation_id: UUID, request: Request, response: Response, token: GuestToken = None,
) -> dict:
    user = _optional_user(request)
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.recommendations.get(recommendation_id, owner_id=user.id if user else None, token=token)


@router.get("/recommendations/{recommendation_id}/trace", response_model=TraceRead, response_model_exclude_unset=True)
def trace(recommendation_id: UUID, request: Request, response: Response, token: GuestToken = None) -> dict:
    user = _optional_user(request)
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.recommendations.trace(recommendation_id, owner_id=user.id if user else None, token=token)


@router.post("/recommendations/{recommendation_id}/sensitivity", response_model=SensitivityRead)
def sensitivity(
    recommendation_id: UUID, body: SensitivityBody, request: Request, response: Response, token: GuestToken = None,
) -> dict:
    user = _optional_user(request)
    parsed, errors = {}, {}
    for index, raw in enumerate(body.scenarios):
        try:
            scenario = SensitivityScenario.model_validate(raw)
        except ValidationError as error:
            fields = [
                {"field": ".".join(map(str, issue["loc"])) or "scenario", "code": issue["type"]}
                for issue in error.errors()
            ]
            errors[index] = {"error": {
                "code": "INVALID_SCENARIO", "detail": "Invalid sensitivity scenario", "fieldErrors": fields,
            }}
        else:
            parsed[index] = (scenario.v, scenario.weights)
    snapshot_hash, results = request.app.state.recommendations.sensitivity(
        recommendation_id, owner_id=user.id if user else None, token=token, scenarios=parsed,
    )
    results.update(errors)
    response.headers["Cache-Control"] = "no-store"
    return {
        "id": recommendation_id, "snapshotHash": snapshot_hash,
        "scenarios": [dict(results[index], index=index) for index in range(len(body.scenarios))],
    }


@router.post(
    "/recommendations/{recommendation_id}/rerun", status_code=201, response_model=RecommendationRead,
    responses={200: {"description": "Idempotent replay", "model": RecommendationRead}},
)
def rerun(
    recommendation_id: UUID, body: RerunBody, request: Request, response: Response,
    user: Annotated[User, Depends(write_buyer)], key: RequestKey = None,
) -> dict:
    decision = request.app.state.bus.execute(RerunRecommendation(user.id, recommendation_id, body.source, key))
    return _created(response, decision)
