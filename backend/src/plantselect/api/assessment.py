from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field, StringConstraints, model_validator

from plantselect.api.catalog import Schema, Source, Version, execute, payload_page, write_admin
from plantselect.api.identity import authenticated, csrf_protected
from plantselect.modules.assessment.application import PublishScale, PublishSet, ReviseAssessment, SubmitAssessment
from plantselect.modules.catalog.application import require_role
from plantselect.modules.identity.domain import Forbidden, Role, User


router = APIRouter(prefix="/api/v1")
Provenance = Literal["REAL", "DEMO"]
RatingTerm = Annotated[str, StringConstraints(pattern=r"^[A-Z]{1,8}$")]
Comment = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class PublishSetBody(Schema):
    category_id: UUID
    provenance: Provenance
    expert_ids: frozenset[UUID] = Field(min_length=2, max_length=30)
    rating_scale_id: UUID | None = None
    weight_scale_id: UUID | None = None


Coordinate = Annotated[Decimal, Field(ge=0, le=1, decimal_places=6)]
ScaleCode = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{0,39}$")]


class ScaleEntry(Schema):
    code: RatingTerm
    value: tuple[Coordinate, Coordinate, Coordinate, Coordinate]


class ScaleBody(Schema):
    code: ScaleCode
    purpose: Literal["WEIGHT", "RATING"]
    terms: list[ScaleEntry] = Field(min_length=7, max_length=7)

    @model_validator(mode="after")
    def validate_order(self):
        expected = ("VL", "L", "ML", "M", "MH", "H", "VH") if self.purpose == "WEIGHT" else (
            "VP", "P", "MP", "F", "MG", "G", "VG",
        )
        if tuple(term.code for term in self.terms) != expected:
            raise ValueError("Invalid scale term order")
        values = [term.value for term in self.terms]
        if any(tuple(sorted(value)) != value for value in values):
            raise ValueError("Each term must be an ordered trapezoid")
        if any(any(x > y for x, y in zip(left, right, strict=True))
               for left, right in zip(values, values[1:])):
            raise ValueError("Scale levels must be nondecreasing")
        return self


class CriterionRead(Schema):
    id: UUID
    code: str
    version: int
    name: str
    direction: Literal["MIN", "MAX"]
    source_kind: str
    unit: str | None
    assessment_scale_id: UUID | None
    default_term_code: str


class SetRead(Schema):
    id: UUID
    category_id: UUID
    version: int
    provenance: Provenance
    status: str
    panel_id: UUID
    weight_scale_id: UUID
    criteria: list[CriterionRead]


class SetPage(Schema):
    items: list[SetRead]
    next_cursor: UUID | None


class TermRead(Schema):
    code: str
    ordinal: int
    value: tuple[Decimal, Decimal, Decimal, Decimal]


class ScaleRead(Schema):
    id: UUID
    code: str
    version: int
    purpose: str
    terms: list[TermRead]


class ScalePage(Schema):
    items: list[ScaleRead]
    next_cursor: UUID | None


class RevisionBody(Schema):
    term: RatingTerm
    source: Source
    comment: Comment


class SubmitBody(RevisionBody):
    set_id: UUID
    plant_id: UUID
    criterion_version_id: UUID
    scale_version_id: UUID


class ReviseBody(RevisionBody):
    expected_version: Version


class AssessmentRead(Schema):
    id: UUID
    set_id: UUID
    criterion_id: UUID
    plant_id: UUID
    expert_id: UUID
    version: int
    revision: int
    scale_id: UUID
    term_code: str
    provenance: Provenance
    source: str
    comment: str
    created_at: datetime
    revised_at: datetime


class AssessmentPage(Schema):
    items: list[AssessmentRead]
    next_cursor: UUID | None


class CoverageCell(Schema):
    criterion_id: UUID
    code: str
    expected: int
    received: int
    complete: bool
    disagreement: bool
    aggregated: tuple[Decimal, Decimal, Decimal, Decimal] | None


class CoverageRow(Schema):
    id: UUID
    cultivar: str
    complete: bool
    criteria: list[CoverageCell]


class CoveragePage(Schema):
    items: list[CoverageRow]
    next_cursor: UUID | None
    provenance: Provenance


def reader(user: Annotated[User, Depends(authenticated)]):
    if not {Role.EXPERT, Role.ADMIN} & user.roles:
        raise Forbidden("Expert or administrator role required")
    return user


def writer(user: Annotated[User, Depends(csrf_protected)]):
    return require_role(user, Role.EXPERT)


def own_expert(user):
    return None if Role.ADMIN in user.roles else user.id


def assessment_read(row):
    data = dict(row)
    data.setdefault("revision", data["version"])
    return AssessmentRead.model_validate(data)


@router.get("/criteria/sets")
def list_sets(
    request: Request,
    category_id: Annotated[UUID | None, Query(alias="categoryId")] = None,
    provenance: Provenance = "REAL", cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> SetPage:
    rows = request.app.state.assessments.sets(category_id, provenance, cursor, limit + 1)
    return SetPage.model_validate(payload_page(rows, limit))


@router.post("/criteria/sets", status_code=201)
def publish_set(request: Request, body: PublishSetBody,
                _: Annotated[User, Depends(write_admin)]) -> SetRead:
    row = execute(request, PublishSet(
        body.category_id, body.provenance, body.expert_ids, body.rating_scale_id, body.weight_scale_id,
    ))
    return SetRead.model_validate(row)


@router.get("/linguistic-scales")
def list_scales(
    request: Request, purpose: Literal["WEIGHT", "RATING"] | None = None, cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> ScalePage:
    rows = request.app.state.assessments.scales(purpose, cursor, limit + 1)
    data = payload_page(rows, limit)
    data["items"] = [dict(row, terms=[
        {key: value for key, value in term.items() if key != "scale_id"}
        for term in row["terms"]
    ]) for row in data["items"]]
    return ScalePage.model_validate(data)


@router.post("/linguistic-scales", status_code=201)
def publish_scale(body: ScaleBody, request: Request,
                  _: Annotated[User, Depends(write_admin)]) -> ScaleRead:
    row = execute(request, PublishScale(body.code, body.purpose, tuple(
        {"code": term.code, "value": list(term.value)} for term in body.terms
    )))
    return ScaleRead.model_validate(dict(row, terms=[
        {key: value for key, value in term.items() if key != "scale_id"}
        for term in row["terms"]
    ]))


@router.get("/expert-assessments")
def assessments(
    request: Request, actor: Annotated[User, Depends(reader)],
    plant_id: Annotated[UUID | None, Query(alias="plantId")] = None,
    criterion_id: Annotated[UUID | None, Query(alias="criterionId")] = None,
    set_id: Annotated[UUID | None, Query(alias="setId")] = None,
    cursor: UUID | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> AssessmentPage:
    rows = request.app.state.assessments.page(
        cursor=cursor, limit=limit + 1, expert_id=own_expert(actor),
        plant_id=plant_id, criterion_id=criterion_id, set_id=set_id,
    )
    data = payload_page(rows, limit)
    data["items"] = [assessment_read(row) for row in data["items"]]
    return AssessmentPage.model_validate(data)


@router.get("/expert-assessments/coverage")
def coverage(
    request: Request, _: Annotated[User, Depends(reader)],
    set_id: Annotated[UUID, Query(alias="setId")], cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> CoveragePage:
    provenance, rows = request.app.state.assessments.coverage(set_id, cursor, limit + 1)
    return CoveragePage.model_validate(dict(payload_page(rows, limit), provenance=provenance))


@router.post("/expert-assessments", status_code=201)
def submit(body: SubmitBody, request: Request,
           actor: Annotated[User, Depends(writer)]) -> AssessmentRead:
    return assessment_read(request.app.state.bus.execute(SubmitAssessment(
        actor.id, body.set_id, body.plant_id, body.criterion_version_id, body.scale_version_id,
        body.term, body.source, body.comment,
    )))


@router.get("/expert-assessments/{assessment_id}/revisions")
def history(assessment_id: UUID, request: Request,
            actor: Annotated[User, Depends(reader)]) -> list[AssessmentRead]:
    return [assessment_read(row) for row in request.app.state.assessments.history(
        assessment_id, own_expert(actor),
    )]


@router.patch("/expert-assessments/{assessment_id}")
def revise(assessment_id: UUID, body: ReviseBody, request: Request,
           actor: Annotated[User, Depends(writer)]) -> AssessmentRead:
    return assessment_read(request.app.state.bus.execute(ReviseAssessment(
        actor.id, assessment_id, body.expected_version, body.term, body.source, body.comment,
    )))
