from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID, uuid4

from plantselect.decision_engine.fuzzy_vikor import Trapezoid, aggregate
from plantselect.messaging import Command, Event
from plantselect.modules.catalog.domain import Conflict, InvalidCatalogData, RecordNotFound
from plantselect.modules.identity.domain import Forbidden


@dataclass(frozen=True)
class PublishSet(Command):
    category_id: UUID
    provenance: str
    members: frozenset[UUID]
    rating_scale_id: UUID | None = None
    weight_scale_id: UUID | None = None


@dataclass(frozen=True)
class PublishScale(Command):
    code: str
    purpose: str
    entries: tuple[dict, ...]


@dataclass(frozen=True)
class SubmitAssessment(Command):
    expert_id: UUID
    set_id: UUID
    plant_id: UUID
    criterion_id: UUID
    scale_id: UUID
    term: str
    source: str
    comment: str


@dataclass(frozen=True)
class ReviseAssessment(Command):
    expert_id: UUID
    id: UUID
    expected_version: int
    term: str
    source: str
    comment: str


class AssessmentService:
    def __init__(self, unit_of_work):
        self.unit_of_work = unit_of_work

    def publish_set(self, cmd, uow):
        category = uow.catalog.category(cmd.category_id, lock=True)
        if category is None or not category["active"]:
            raise RecordNotFound("Active category not found")
        if category["code"] != "HYDRANGEA_PANICULATA":
            raise InvalidCatalogData("No criterion template for this category")
        repository = uow.assessments
        if len(cmd.members) < 2 or repository.active_experts(expert_ids=cmd.members) != cmd.members:
            raise InvalidCatalogData("At least two active experts are required")
        weight_scale_id = cmd.weight_scale_id or repository.baseline_weight_scale_id()
        weight = repository.scale(weight_scale_id)
        if weight is None or weight["purpose"] != "WEIGHT":
            raise InvalidCatalogData("Unknown weight scale")
        if cmd.rating_scale_id is not None:
            scale = repository.scale(cmd.rating_scale_id)
            if scale is None or scale["purpose"] != "RATING":
                raise InvalidCatalogData("Unknown rating scale")
        criterion_ids = [
            repository.rated_variant(row, cmd.rating_scale_id, uuid4())
            if row["source_kind"] == "EXPERT" and cmd.rating_scale_id else row["id"]
            for row in repository.baseline()
        ]
        published = repository.publish({
            "id": uuid4(), "panel_id": uuid4(), "category_id": cmd.category_id,
            "weight_scale_id": weight_scale_id, "provenance": cmd.provenance,
        }, sorted(cmd.members), criterion_ids)
        self._emit(uow, cmd, "CriterionSetPublished", published)
        return dict(published, criteria=repository.set_criteria(published["id"]))

    def publish_scale(self, cmd, uow):
        row = uow.assessments.publish_scale(uuid4(), cmd.code, cmd.purpose, cmd.entries)
        if row is None:
            raise Conflict("The scale purpose cannot change between versions")
        self._emit(uow, cmd, "LinguisticScalePublished", row)
        return row

    def submit(self, cmd, uow):
        repository = uow.assessments
        config = self._eligible(uow, cmd.set_id, cmd.plant_id, cmd.expert_id)
        criterion = next((row for row in repository.set_criteria(cmd.set_id)
                          if row["id"] == cmd.criterion_id), None)
        if criterion is None or criterion["source_kind"] != "EXPERT":
            raise InvalidCatalogData("Criterion does not accept expert ratings in this set")
        if criterion["assessment_scale_id"] != cmd.scale_id:
            raise InvalidCatalogData("The rating scale does not match the criterion")
        self._validate_term(repository, cmd.scale_id, cmd.term)
        root = repository.create_assessment({
            "id": uuid4(), "set_id": cmd.set_id, "plant_id": cmd.plant_id,
            "criterion_id": cmd.criterion_id, "expert_id": cmd.expert_id,
        })
        if root is None:
            raise Conflict("An assessment already exists for this expert and criterion")
        revision = self._write_revision(uow, cmd, root, cmd.scale_id, 1, config["provenance"])
        return self._result(root, revision)

    def revise(self, cmd, uow):
        repository = uow.assessments
        root = repository.assessment(cmd.id, lock=True)
        if root is None or root["expert_id"] != cmd.expert_id:
            raise RecordNotFound("Assessment not found")
        if root["version"] != cmd.expected_version:
            raise Conflict("The assessment has changed")
        config = self._eligible(uow, root["set_id"], root["plant_id"], root["expert_id"])
        criterion = next(row for row in repository.set_criteria(root["set_id"])
                         if row["id"] == root["criterion_id"])
        scale_id = criterion["assessment_scale_id"]
        self._validate_term(repository, scale_id, cmd.term)
        version = cmd.expected_version + 1
        repository.revise_assessment(cmd.id, version)
        revision = self._write_revision(uow, cmd, root, scale_id, version, config["provenance"])
        return self._result(dict(root, version=version), revision)

    def scales(self, purpose, cursor, limit):
        with self.unit_of_work() as uow:
            return uow.assessments.scales(purpose, cursor, limit)

    def sets(self, category, provenance, cursor, limit):
        with self.unit_of_work() as uow:
            return [dict(row, criteria=uow.assessments.set_criteria(row["id"]))
                    for row in uow.assessments.sets(category, provenance, cursor, limit)]

    def page(self, **filters):
        with self.unit_of_work() as uow:
            return uow.assessments.page(**filters)

    def history(self, assessment_id, expert_id):
        with self.unit_of_work() as uow:
            root = uow.assessments.assessment(assessment_id)
            if root is None or (expert_id is not None and root["expert_id"] != expert_id):
                raise RecordNotFound("Assessment not found")
            return [self._result(root, revision) for revision in uow.assessments.history(assessment_id)]

    def coverage(self, set_id, cursor, limit):
        with self.unit_of_work() as uow:
            repo = uow.assessments
            config = repo.get_set(set_id)
            if config is None:
                raise RecordNotFound("Criterion set not found")
            plant_rows = uow.catalog.page(cursor=cursor, limit=limit, category_id=config["category_id"])
            expert_ids = repo.active_experts(panel_id=config["panel_id"])
            criteria = [row for row in repo.set_criteria(set_id) if row["source_kind"] == "EXPERT"]
            grouped = defaultdict(list)
            for rating in repo.panel_ratings(
                set_id=set_id, plant_ids=[row["id"] for row in plant_rows],
                expert_ids=expert_ids, provenance=config["provenance"],
            ):
                grouped[rating["plant_id"], rating["criterion_id"]].append(rating)
            rows = []
            for plant in plant_rows:
                cells = [self._cell(criterion, grouped[plant["id"], criterion["id"]], len(expert_ids))
                         for criterion in criteria]
                rows.append({"id": plant["id"], "cultivar": plant["cultivar"], "criteria": cells,
                             "complete": bool(cells) and all(cell["complete"] for cell in cells)})
            return config["provenance"], rows

    @staticmethod
    def _eligible(uow, set_id, plant_id, expert_id):
        config = uow.assessments.get_set(set_id, lock=True)
        if config is None:
            raise RecordNotFound("Criterion set not found")
        if config["status"] != "PUBLISHED":
            raise Conflict("The criterion set is retired")
        plant = uow.catalog.plant(plant_id)
        category = uow.catalog.category(config["category_id"])
        if plant is None or plant["status"] != "ACTIVE" or not category["active"]:
            raise RecordNotFound("Active plant not found")
        if plant["category_id"] != config["category_id"]:
            raise InvalidCatalogData("Plant and criterion set belong to different categories")
        if expert_id not in uow.assessments.active_experts(panel_id=config["panel_id"]):
            raise Forbidden("An active member of this panel is required")
        return config

    @staticmethod
    def _validate_term(repo, scale_id, term):
        if repo.term(scale_id, term) is None:
            raise InvalidCatalogData("Unknown rating term")

    @staticmethod
    def _result(root, revision):
        return dict(root, scale_id=revision["scale_id"], term_code=revision["term_code"],
                    source=revision["source"], comment=revision["comment"], revision=revision["revision"],
                    provenance=revision["provenance"], revised_at=revision["created_at"])

    def _write_revision(self, uow, cmd, root, scale_id, version, provenance):
        revision = uow.assessments.add_revision({
            "assessment_id": root["id"], "revision": version, "scale_id": scale_id,
            "term_code": cmd.term, "source": cmd.source, "comment": cmd.comment, "provenance": provenance,
        })
        event_type = "ExpertEvaluationSubmitted" if version == 1 else "ExpertEvaluationRevised"
        self._emit(uow, cmd, event_type, dict(root, version=version))
        return revision

    @staticmethod
    def _emit(uow, cmd, event_type, row):
        payload = {"id": str(row["id"]), "version": row["version"]}
        for key in ("plant_id", "criterion_id", "set_id", "category_id"):
            if key in row:
                payload[key] = str(row[key])
        uow.add_event(Event(event_type, row["id"], row["version"], payload, cmd.correlation_id, cmd.command_id))

    @staticmethod
    def _cell(criterion, ratings, expected):
        complete = expected >= 2 and len(ratings) == expected
        disagreement = bool(ratings) and max(x["ordinal"] for x in ratings) - min(
            x["ordinal"] for x in ratings
        ) >= 3
        value = None
        if complete:
            number = aggregate(tuple(Trapezoid(*row["value"]) for row in ratings))
            value = (number.a, number.b, number.c, number.d)
        return {"criterionId": criterion["id"], "code": criterion["code"], "expected": expected,
                "received": len(ratings), "complete": complete, "disagreement": disagreement,
                "aggregated": value}
