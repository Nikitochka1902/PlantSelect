from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BeforeValidator, Field, StringConstraints, model_validator

from plantselect.api.catalog import Schema, Version, payload_page
from plantselect.api.identity import authenticated, csrf_protected
from plantselect.modules.catalog.application import require_role
from plantselect.modules.garden.application import SaveGardenProfile, SavePreferenceProfile
from plantselect.modules.identity.domain import Role, User


router = APIRouter(prefix="/api/v1")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
Term = Annotated[str, StringConstraints(pattern=r"^[A-Z]{1,8}$")]
CriterionCode = Annotated[str, StringConstraints(pattern=r"^C[1-9][0-9]{0,3}$")]
ZeroWeight = Annotated[int, Field(strict=True, ge=0, le=0)]
Meters = Annotated[Decimal, Field(gt=0, le=99999, max_digits=8, decimal_places=3)]
Dimension = Annotated[Decimal, Field(ge=0, le=99999, max_digits=8, decimal_places=3)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
MatchVersion = Annotated[str, Header(alias="If-Match", pattern=r'^(?:"[1-9][0-9]*"|[1-9][0-9]*)$', max_length=12)]


def normalize_zero_weight(value):
    return 0 if value == "0" else value


WeightValue = Annotated[Term | ZeroWeight, BeforeValidator(normalize_zero_weight)]
WeightTerms = Annotated[dict[CriterionCode, WeightValue], Field(max_length=100)]


class GardenConditions(Schema):
    region_code: Code | None = None
    climate_zone: Code | None = None
    winter_min: Annotated[Decimal, Field(ge=-80, le=20, decimal_places=2)] | None = None
    light_code: Literal["SUN", "PARTIAL_SHADE", "SHADE"] | None = None
    soil_code: Code | None = None
    ph: Annotated[Decimal, Field(ge=0, le=14, decimal_places=2)] | None = None
    moisture_code: Code | None = None
    area: Annotated[Decimal, Field(gt=0, max_digits=13, decimal_places=3)] | None = None
    height_limit: Meters | None = None
    width_limit: Meters | None = None


class GardenCreate(Schema):
    name: Name
    conditions: GardenConditions


class GardenPatch(Schema):
    expected_version: Version
    name: Name | None = None
    conditions: GardenConditions | None = None

    @model_validator(mode="after")
    def require_changes(self):
        if "name" in self.model_fields_set and self.name is None:
            raise ValueError("name cannot be null")
        if "conditions" in self.model_fields_set and self.conditions is None:
            raise ValueError("conditions cannot be null")
        if self.name is None and (self.conditions is None or not self.conditions.model_fields_set):
            raise ValueError("At least one garden field must change")
        return self


class GardenRead(GardenCreate):
    id: UUID
    version: int


class GardenPage(Schema):
    items: list[GardenRead]
    next_cursor: UUID | None


class PreferenceOverrides(Schema):
    offer_class: Name | None = None
    purpose: Code | None = None
    max_budget: Money | None = None
    desired_price: Money | None = None
    require_available: bool = True
    require_winter: bool = False
    require_light: bool = False
    require_soil: bool = False
    desired_decorativeness: Term | None = None
    desired_bloom_days: Annotated[int, Field(ge=0, le=366, strict=True)] | None = None
    max_care: Term | None = None
    desired_height: tuple[Dimension, Dimension] | None = None
    desired_width: tuple[Dimension, Dimension] | None = None

    @model_validator(mode="after")
    def valid_intervals(self):
        if "offer_class" in self.model_fields_set and self.offer_class is None:
            raise ValueError("offerClass cannot be null")
        for interval in (self.desired_height, self.desired_width):
            if interval is not None and interval[0] > interval[1]:
                raise ValueError("Desired dimension range must be ordered")
        return self


class PreferenceSettings(PreferenceOverrides):
    offer_class: Name


class PreferenceCreate(Schema):
    name: Name
    garden_id: UUID
    set_id: UUID
    settings: PreferenceSettings
    weights: WeightTerms = Field(default_factory=dict)


class PreferencePatch(Schema):
    expected_version: Version
    name: Name | None = None
    settings: PreferenceOverrides | None = None
    weights: WeightTerms | None = None

    @model_validator(mode="after")
    def require_changes(self):
        for field in ("name", "settings", "weights"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if not (self.name is not None or self.weights is not None or
                (self.settings and self.settings.model_fields_set)):
            raise ValueError("At least one preset field must change")
        return self


class PreferenceRead(PreferenceCreate):
    id: UUID
    version: int


class PreferencePage(Schema):
    items: list[PreferenceRead]
    next_cursor: UUID | None


def read_buyer(response: Response, user: Annotated[User, Depends(authenticated)]) -> User:
    response.headers["Cache-Control"] = "no-store"
    return require_role(user, Role.BUYER)


def write_buyer(response: Response, user: Annotated[User, Depends(csrf_protected)]) -> User:
    response.headers["Cache-Control"] = "no-store"
    return require_role(user, Role.BUYER)


def garden_read(row):
    return GardenRead(
        id=row["id"], name=row["name"], version=row["version"],
        conditions=GardenConditions(**{key: row[key] for key in GardenConditions.model_fields}),
    )


def preference_read(row):
    return PreferenceRead.model_validate({key: row[key] for key in PreferenceRead.model_fields})


def entity_version(response, row):
    response.headers["ETag"] = f'"{row["version"]}"'


@router.get("/garden-profiles")
def list_gardens(
    request: Request,
    buyer: Annotated[User, Depends(read_buyer)],
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> GardenPage:
    rows = request.app.state.garden.gardens(buyer.id, cursor, limit + 1)
    page = payload_page(rows, limit)
    return GardenPage(items=[garden_read(row) for row in page["items"]], next_cursor=page["next_cursor"])


@router.post("/garden-profiles", status_code=201)
def create_garden(
    body: GardenCreate, request: Request, response: Response,
    buyer: Annotated[User, Depends(write_buyer)],
) -> GardenRead:
    values = {"name": body.name, **body.conditions.model_dump()}
    row = request.app.state.bus.execute(SaveGardenProfile(buyer.id, values))
    entity_version(response, row)
    return garden_read(row)


@router.get("/garden-profiles/{garden_id}")
def get_garden(
    garden_id: UUID, request: Request, response: Response,
    buyer: Annotated[User, Depends(read_buyer)],
) -> GardenRead:
    row = request.app.state.garden.garden(garden_id, buyer.id)
    entity_version(response, row)
    return garden_read(row)


@router.patch("/garden-profiles/{garden_id}")
def update_garden(
    garden_id: UUID, body: GardenPatch, request: Request, response: Response,
    buyer: Annotated[User, Depends(write_buyer)],
) -> GardenRead:
    values = body.conditions.model_dump(exclude_unset=True) if body.conditions else {}
    if body.name is not None:
        values["name"] = body.name
    row = request.app.state.bus.execute(SaveGardenProfile(buyer.id, values, garden_id, body.expected_version))
    entity_version(response, row)
    return garden_read(row)


@router.delete("/garden-profiles/{garden_id}", status_code=204)
def archive_garden(
    garden_id: UUID, request: Request, expected_version: MatchVersion,
    buyer: Annotated[User, Depends(write_buyer)],
) -> Response:
    request.app.state.bus.execute(SaveGardenProfile(
        buyer.id, {}, garden_id, int(expected_version.strip('"')), archive=True,
    ))
    return Response(status_code=204)


@router.get("/preference-profiles")
def list_preferences(
    request: Request,
    buyer: Annotated[User, Depends(read_buyer)],
    garden_id: Annotated[UUID | None, Query(alias="gardenId")] = None,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PreferencePage:
    rows = request.app.state.garden.preferences(buyer.id, garden_id, cursor, limit + 1)
    page = payload_page(rows, limit)
    return PreferencePage(items=[preference_read(row) for row in page["items"]], next_cursor=page["next_cursor"])


@router.post("/preference-profiles", status_code=201)
def create_preference(
    body: PreferenceCreate, request: Request, response: Response,
    buyer: Annotated[User, Depends(write_buyer)],
) -> PreferenceRead:
    values = body.model_dump()
    values["settings"] = body.settings.model_dump(mode="json")
    row = request.app.state.bus.execute(SavePreferenceProfile(buyer.id, values))
    entity_version(response, row)
    return preference_read(row)


@router.get("/preference-profiles/{profile_id}")
def get_preference(
    profile_id: UUID, request: Request, response: Response,
    buyer: Annotated[User, Depends(read_buyer)],
) -> PreferenceRead:
    row = request.app.state.garden.preference(profile_id, buyer.id)
    entity_version(response, row)
    return preference_read(row)


@router.patch("/preference-profiles/{profile_id}")
def update_preference(
    profile_id: UUID, body: PreferencePatch, request: Request, response: Response,
    buyer: Annotated[User, Depends(write_buyer)],
) -> PreferenceRead:
    values = body.model_dump(exclude={"expected_version"}, exclude_unset=True)
    if body.settings is not None:
        values["settings"] = body.settings.model_dump(mode="json", exclude_unset=True)
    row = request.app.state.bus.execute(SavePreferenceProfile(
        buyer.id, values, profile_id, body.expected_version,
    ))
    entity_version(response, row)
    return preference_read(row)


@router.delete("/preference-profiles/{profile_id}", status_code=204)
def archive_preference(
    profile_id: UUID, request: Request, expected_version: MatchVersion,
    buyer: Annotated[User, Depends(write_buyer)],
) -> Response:
    request.app.state.bus.execute(SavePreferenceProfile(
        buyer.id, {}, profile_id, int(expected_version.strip('"')), archive=True,
    ))
    return Response(status_code=204)
