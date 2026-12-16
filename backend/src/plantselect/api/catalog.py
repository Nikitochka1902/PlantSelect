import csv
import io
import json
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, field_serializer,
    HttpUrl, StringConstraints, ValidationError, model_validator,
)
from sqlalchemy.exc import IntegrityError

from plantselect.api.identity import authenticated, csrf_protected
from plantselect.modules.catalog.application import AddPlant, SaveCategory, UpdatePlant, require_role
from plantselect.modules.catalog.domain import CatalogError, Conflict, InvalidCatalogData, PlantStatus
from plantselect.modules.identity.domain import Role, User


router = APIRouter(prefix="/api/v1")
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Source = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
Version = Annotated[int, Field(ge=1, strict=True)]
Meters = Annotated[Decimal, Field(gt=0, le=99999, max_digits=8, decimal_places=3)]
Temperature = Annotated[Decimal, Field(ge=-80, le=20, decimal_places=2)]
Days = Annotated[int, Field(ge=0, le=366, strict=True)]
Years = Annotated[Decimal, Field(ge=0, le=99999, max_digits=8, decimal_places=3)]


def camel(field):
    name, *tail = field.split("_")
    return name + "".join(word.title() for word in tail)


class Schema(BaseModel):
    model_config = ConfigDict(alias_generator=camel, populate_by_name=True, extra="forbid")


class CategoryInput(Schema):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{0,39}$")]
    name: Name


class CategoryPatch(Schema):
    expected_version: Version
    name: Name
    active: bool


class CategoryRead(CategoryInput):
    id: UUID
    active: bool
    version: int


class SiteConstraints(Schema):
    purposes: list[Name] | None = Field(default=None, max_length=30)
    light_preferred: list[Literal["SUN", "PARTIAL_SHADE", "SHADE"]] | None = None
    light_allowed: list[Literal["SUN", "PARTIAL_SHADE", "SHADE"]] | None = None
    soil_preferred: list[Name] | None = None
    soil_allowed: list[Name] | None = None
    moisture_preferred: list[Name] | None = None
    moisture_allowed: list[Name] | None = None
    ph_preferred: tuple[float, float] | None = None
    ph_allowed: tuple[float, float] | None = None

    @model_validator(mode="after")
    def valid_intervals(self):
        for factor in ("light", "soil", "moisture", "ph"):
            preferred, allowed = getattr(self, f"{factor}_preferred"), getattr(self, f"{factor}_allowed")
            if allowed is None and preferred is None:
                continue
            if not allowed or not preferred:
                raise ValueError(f"{factor}: preferred and allowed values are required")
            if factor == "ph":
                valid = 0 <= allowed[0] <= preferred[0] <= preferred[1] <= allowed[1] <= 14
            else:
                valid = set(preferred) <= set(allowed)
            if not valid:
                raise ValueError(f"{factor}: invalid preferred or allowed values")
        return self


class Characteristics(Schema):
    source: Source
    observed_at: AwareDatetime
    height_min: Meters | None = None
    height_max: Meters | None = None
    width_min: Meters | None = None
    width_max: Meters | None = None
    winter_low: Temperature | None = None
    winter_high: Temperature | None = None
    bloom_days_low: Days | None = None
    bloom_days_high: Days | None = None
    effect_years_low: Years | None = None
    effect_years_high: Years | None = None
    site_constraints: SiteConstraints = Field(default_factory=SiteConstraints)

    @model_validator(mode="after")
    def validate_pairs(self):
        for lo, hi in (
            ("height_min", "height_max"), ("width_min", "width_max"),
            ("winter_low", "winter_high"), ("bloom_days_low", "bloom_days_high"),
            ("effect_years_low", "effect_years_high"),
        ):
            left, right = getattr(self, lo), getattr(self, hi)
            if (left is None) != (right is None) or (left is not None and left > right):
                raise ValueError(f"Invalid interval: {lo}, {hi}")
        return self


class Offer(Schema):
    sku: Name
    class_code: Name
    container_l: Meters
    age_group: Name
    price: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
    available: bool
    observed_at: AwareDatetime
    source: Source


class Image(Schema):
    url: HttpUrl
    alt: Name

    @field_serializer("url")
    def serialize_url(self, url):
        return str(url)


class OfferRead(Offer):
    id: UUID


class ImageRead(Image):
    id: UUID
    position: int


class PlantFields(Schema):
    species: Name
    cultivar: Name
    category_id: UUID
    trade_name: Name | None = None
    source: Source


class PlantData(PlantFields):
    characteristics: Characteristics | None = None
    offers: list[Offer] = Field(default_factory=list, max_length=100)
    images: list[Image] = Field(default_factory=list, max_length=20)


class PlantPatch(Schema):
    expected_version: Version
    source: Source | None = None
    trade_name: Name | None = None
    status: PlantStatus | None = None
    characteristics: Characteristics | None = None
    offers: list[Offer] | None = Field(default=None, max_length=100)
    images: list[Image] | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def validate_patch(self):
        if self.model_fields_set == {"expected_version"}:
            raise ValueError("At least one field must change")
        for field in ("source", "status", "offers", "images"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class PlantCard(PlantFields):
    id: UUID
    status: PlantStatus
    version: int


class PlantDetail(PlantCard):
    characteristics: Characteristics | None
    offers: list[OfferRead]
    images: list[ImageRead]


class PlantPage(Schema):
    items: list[PlantCard]
    next_cursor: UUID | None


class PublicPlantCard(PlantCard):
    offer: OfferRead | None = None


class PublicPlantPage(Schema):
    items: list[PublicPlantCard]
    next_cursor: UUID | None


class OfferClass(Schema):
    code: str
    container_l: Decimal
    age_group: str


class OfferClasses(Schema):
    items: list[OfferClass]


class CategoryPage(Schema):
    items: list[CategoryRead]
    next_cursor: UUID | None


def write_admin(user: Annotated[User, Depends(csrf_protected)]):
    return require_role(user, Role.ADMIN)


def read_admin(user: Annotated[User, Depends(authenticated)]):
    return require_role(user, Role.ADMIN)


def execute(request, command):
    try:
        return request.app.state.bus.execute(command)
    except IntegrityError as error:
        if error.orig.sqlstate == "23505":
            raise Conflict("A unique catalog key already exists") from None
        raise


def plant_detail(row):
    data = dict(row)
    if data["characteristics"] is not None:
        data["characteristics"] = {k: v for k, v in data["characteristics"].items() if k != "plant_id"}
    data["offers"] = [{k: v for k, v in x.items() if k != "plant_id"} for x in data["offers"]]
    data["images"] = [{k: v for k, v in x.items() if k != "plant_id"} for x in data["images"]]
    return PlantDetail.model_validate(data)


def payload_page(rows, limit):
    return {"items": rows[:limit], "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None}


@router.get("/categories")
def categories(request: Request, cursor: UUID | None = None,
               limit: Annotated[int, Query(ge=1, le=100)] = 25) -> CategoryPage:
    return CategoryPage.model_validate(payload_page(request.app.state.catalog.categories(cursor, limit + 1), limit))


@router.post("/categories", status_code=201)
def create_category(body: CategoryInput, request: Request,
                    _: Annotated[User, Depends(write_admin)]) -> CategoryRead:
    return CategoryRead.model_validate(execute(request, SaveCategory(body.model_dump())))


@router.patch("/categories/{category_id}")
def edit_category(category_id: UUID, body: CategoryPatch, request: Request,
                  _: Annotated[User, Depends(write_admin)]) -> CategoryRead:
    return CategoryRead.model_validate(execute(request, SaveCategory(
        body.model_dump(exclude={"expected_version"}), category_id, body.expected_version,
    )))


@router.get("/plants")
def plants(request: Request, category_id: Annotated[UUID | None, Query(alias="categoryId")] = None,
           available: bool | None = None, cursor: UUID | None = None,
           q: Annotated[str | None, Query(max_length=160)] = None,
           limit: Annotated[int, Query(ge=1, le=100)] = 25) -> PublicPlantPage:
    rows = request.app.state.catalog.cards(
        cursor=cursor, limit=limit + 1, category_id=category_id, available=available, search=q,
    )
    return PublicPlantPage.model_validate(payload_page(rows, limit))


@router.get("/plants/offer-classes")
def offer_classes(request: Request, category_id: Annotated[UUID, Query(alias="categoryId")]) -> OfferClasses:
    return OfferClasses.model_validate({"items": request.app.state.catalog.offer_classes(category_id)})


@router.post("/plants", status_code=201)
def create_plant(body: PlantData, request: Request,
                 _: Annotated[User, Depends(write_admin)]) -> PlantDetail:
    return plant_detail(execute(request, AddPlant(body.model_dump())))


class Transfer(Schema):
    records: list[dict] | None = Field(default=None, max_length=200)
    csv: str | None = Field(default=None, max_length=1_000_000)
    dry_run: bool = True

    @model_validator(mode="after")
    def validate_format(self):
        if (self.records is None) == (self.csv is None):
            raise ValueError("Supply records or csv")
        return self


@router.get("/plants/transfer")
def export_plants(request: Request, _: Annotated[User, Depends(read_admin)],
                  format: Literal["json", "csv"] = "json", cursor: UUID | None = None,
                  limit: Annotated[int, Query(ge=1, le=100)] = 100):
    catalog = request.app.state.catalog
    rows = catalog.page(cursor=cursor, limit=limit + 1, internal=True)
    records = [
        plant_detail(catalog.detail(row["id"], internal=True))
        .model_dump(mode="json", by_alias=True, exclude={
            "id": True, "status": True, "version": True,
            "offers": {"__all__": {"id"}}, "images": {"__all__": {"id", "position"}},
        })
        for row in rows[:limit]
    ]
    next_cursor = str(rows[limit - 1]["id"]) if len(rows) > limit else None
    if format == "json":
        return {"records": records, "nextCursor": next_cursor}
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(("record",))
    writer.writerows((json.dumps(record, ensure_ascii=False),) for record in records)
    return Response(buffer.getvalue(), media_type="text/csv", headers={"X-Next-Cursor": next_cursor or ""})


@router.post("/plants/transfer")
def import_plants(body: Transfer, request: Request, _: Annotated[User, Depends(write_admin)]):
    raw = body.records
    if raw is None:
        try:
            reader = csv.DictReader(io.StringIO(body.csv, newline=""), strict=True)
            if reader.fieldnames != ["record"]:
                raise ValueError("Expected record column")
            raw = []
            for _, row in zip(range(201), reader):
                if None in row:
                    raise ValueError("Unexpected CSV field")
                raw.append(json.loads(row["record"]))
        except (ValueError, TypeError, csv.Error):
            raise InvalidCatalogData("Invalid catalog CSV") from None
        if len(raw) > 200:
            raise InvalidCatalogData("Maximum 200 records per request")
    results = []
    accepted = []
    # Validate the entire batch before applying individual commands.
    with request.app.state.bus.unit_of_work() as uow:
        for index, item in enumerate(raw, 1):
            try:
                plant = PlantData.model_validate(item)
                command = AddPlant(plant.model_dump(), publish=True)
                with uow.session.begin_nested():
                    request.app.state.catalog.add_plant(command, uow)
                accepted.append((index, command))
            except (ValidationError, CatalogError, IntegrityError) as error:
                results.append({"row": index, "status": "INVALID", "code": getattr(error, "code", "INVALID_RECORD")})
    if body.dry_run or results:
        results.extend({"row": index, "status": "VALID"} for index, _ in accepted)
    else:
        for index, command in accepted:
            try:
                result = execute(request, command)
                results.append({"row": index, "status": "IMPORTED", "id": result["id"]})
            except CatalogError as error:
                results.append({"row": index, "status": "INVALID", "code": error.code})
    return {"dryRun": body.dry_run, "items": sorted(results, key=lambda x: x["row"])}


@router.get("/plants/{plant_id}")
def get_plant(plant_id: UUID, request: Request) -> PlantDetail:
    return plant_detail(request.app.state.catalog.detail(plant_id))


@router.get("/admin/plants/{plant_id}")
def get_internal_plant(plant_id: UUID, request: Request,
                       _: Annotated[User, Depends(read_admin)]) -> PlantDetail:
    return plant_detail(request.app.state.catalog.detail(plant_id, internal=True))


@router.get("/admin/plants")
def list_internal_plants(
    request: Request,
    _: Annotated[User, Depends(read_admin)],
    category_id: Annotated[UUID | None, Query(alias="categoryId")] = None,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PlantPage:
    rows = request.app.state.catalog.page(cursor=cursor, limit=limit + 1, category_id=category_id, internal=True)
    return PlantPage.model_validate(payload_page(rows, limit))


@router.patch("/plants/{plant_id}")
def edit_plant(plant_id: UUID, body: PlantPatch, request: Request,
               _: Annotated[User, Depends(write_admin)]) -> PlantDetail:
    return plant_detail(execute(request, UpdatePlant(
        plant_id, body.expected_version, body.model_dump(exclude_unset=True, exclude={"expected_version"}),
    )))
