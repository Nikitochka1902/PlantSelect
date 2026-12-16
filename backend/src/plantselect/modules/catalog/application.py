from dataclasses import dataclass
from uuid import UUID, uuid4

from plantselect.messaging import Command, Event
from plantselect.modules.catalog.domain import Conflict, InvalidCatalogData, RecordNotFound
from plantselect.modules.identity.domain import Forbidden, Role


@dataclass(frozen=True)
class SaveCategory(Command):
    values: dict
    id: UUID | None = None
    version: int | None = None


@dataclass(frozen=True)
class AddPlant(Command):
    values: dict
    publish: bool = False


@dataclass(frozen=True)
class UpdatePlant(Command):
    id: UUID
    version: int
    values: dict


def require_role(user, role: Role):
    if role not in user.roles:
        raise Forbidden(f"{role.value} role required")
    return user


class CatalogService:
    def __init__(self, unit_of_work):
        self.unit_of_work = unit_of_work

    def save_category(self, cmd, uow):
        if cmd.id is None:
            row = uow.catalog.insert_category(dict(cmd.values, id=uuid4()))
        else:
            current = uow.catalog.category(cmd.id, lock=True)
            self._check_version(current, cmd.version)
            row = uow.catalog.update_category(cmd.id, dict(cmd.values, version=cmd.version + 1))
        self._emit(cmd, uow, "CategoryChanged", row)
        return row

    def add_plant(self, cmd, uow):
        data = dict(cmd.values)
        self._active_category(uow, data["category_id"])
        fields = self._extract_details(data)
        row = uow.catalog.insert_plant(dict(
            data, id=uuid4(), status="ACTIVE" if cmd.publish else "DRAFT",
        ))
        self._save_details(uow, row["id"], fields)
        self._emit(cmd, uow, "PlantAdded", row)
        return uow.catalog.detail(row)

    def update_plant(self, cmd, uow):
        row = uow.catalog.plant(cmd.id, lock=True)
        self._check_version(row, cmd.version)
        data = dict(cmd.values)
        category_id = data.get("category_id", row["category_id"])
        if category_id != row["category_id"]:
            raise InvalidCatalogData("Plant category cannot change after creation")
        if data.get("status", row["status"]) == "ACTIVE":
            self._active_category(uow, category_id)
        fields = self._extract_details(data)
        updated = uow.catalog.update_plant(cmd.id, dict(data, version=cmd.version + 1))
        self._save_details(uow, cmd.id, fields)
        self._emit(cmd, uow, "PlantChanged", updated)
        return uow.catalog.detail(updated)

    def categories(self, cursor, limit):
        with self.unit_of_work() as uow:
            return uow.catalog.categories(cursor, limit)

    def page(self, **filters):
        with self.unit_of_work() as uow:
            return uow.catalog.page(**filters)

    def cards(self, **filters):
        with self.unit_of_work() as uow:
            rows = uow.catalog.page(**filters)
            selected = uow.catalog.card_offers([row["id"] for row in rows])
            return [dict(row, offer=selected.get(row["id"])) for row in rows]

    def offer_classes(self, category_id):
        with self.unit_of_work() as uow:
            self._active_category(uow, category_id)
            return uow.catalog.offer_classes(category_id)

    def detail(self, plant_id, *, internal=False):
        with self.unit_of_work() as uow:
            row = uow.catalog.plant(plant_id)
            if row is None:
                raise RecordNotFound("Plant not found")
            if not internal:
                category = uow.catalog.category(row["category_id"])
                if row["status"] != "ACTIVE" or not category["active"]:
                    raise RecordNotFound("Plant not found")
            return uow.catalog.detail(row)

    @staticmethod
    def _active_category(uow, category_id):
        category = uow.catalog.category(category_id)
        if category is None or not category["active"]:
            raise RecordNotFound("Active category not found")

    @staticmethod
    def _check_version(row, expected):
        if row is None:
            raise RecordNotFound("Catalog record not found")
        if row["version"] != expected:
            raise Conflict("The catalog record has changed")

    @staticmethod
    def _extract_details(values):
        return {key: values.pop(key) for key in ("characteristics", "offers", "images") if key in values}

    @staticmethod
    def _save_details(uow, plant_id, values):
        if "characteristics" in values:
            uow.catalog.replace_characteristics(plant_id, values["characteristics"])
        if "offers" in values:
            uow.catalog.replace_offers(plant_id, values["offers"])
        if "images" in values:
            uow.catalog.replace_images(plant_id, values["images"])

    @staticmethod
    def _emit(cmd, uow, event_type, record):
        payload = {"id": str(record["id"])}
        if "category_id" in record:
            payload["categoryId"] = str(record["category_id"])
        uow.add_event(Event(
            event_type, record["id"], record["version"], payload, cmd.correlation_id, cmd.command_id,
        ))
