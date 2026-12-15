from dataclasses import dataclass
from uuid import UUID, uuid4

from plantselect.messaging import Command, Event
from plantselect.modules.garden.domain import ProfileConflict, ProfileNotFound, criterion_weights


@dataclass(frozen=True)
class SaveGardenProfile(Command):
    owner_id: UUID
    values: dict
    id: UUID | None = None
    expected_version: int | None = None
    archive: bool = False


@dataclass(frozen=True)
class SavePreferenceProfile(Command):
    owner_id: UUID
    values: dict
    id: UUID | None = None
    expected_version: int | None = None
    archive: bool = False


class GardenService:
    def __init__(self, unit_of_work):
        self.unit_of_work = unit_of_work

    def save_garden(self, cmd, uow):
        create = cmd.id is None
        values = dict(cmd.values)
        if create:
            values.update(user_id=cmd.owner_id)
        else:
            row = uow.garden.garden(cmd.id, cmd.owner_id, lock=True)
            self._check_version(row, cmd.expected_version)
            values.update(version=row["version"] + 1, archived=cmd.archive)
        row = uow.garden.save_garden(cmd.id or uuid4(), values, create=create)
        self._emit(cmd, uow, "GardenProfileChanged", row)
        return row

    def save_preference(self, cmd, uow):
        create = cmd.id is None
        values = dict(cmd.values)
        overrides = values.pop("weights", None)
        stored = None
        if create:
            if uow.garden.garden(values["garden_id"], cmd.owner_id, lock=True) is None:
                raise ProfileNotFound("Garden profile not found")
            set_id = values["set_id"]
        else:
            current = uow.garden.preference(cmd.id, cmd.owner_id, lock=True)
            self._check_version(current, cmd.expected_version)
            set_id = current["set_id"]
            values.update(version=current["version"] + 1, archived=cmd.archive)
            if "settings" in values:
                values["settings"] = {**current["settings"], **values["settings"]}

        if create or overrides is not None:
            config = uow.assessments.get_set(set_id, lock=create)
            if config is None or (create and config["status"] != "PUBLISHED"):
                raise ProfileNotFound("Published criterion set not found")
            terms = uow.assessments.terms(config["weight_scale_id"])
            stored = criterion_weights(
                overrides or {}, uow.assessments.set_criteria(set_id), {term["code"]: term["value"] for term in terms},
            )

        row = uow.garden.save_preference(cmd.id or uuid4(), values, create=create)
        if stored is not None:
            uow.garden.replace_weights(row["id"], stored)
        self._emit(cmd, uow, "UserPreferencesChanged", row)
        return dict(row, weights=uow.garden.weights(row["id"]))

    def garden(self, garden_id, owner_id):
        with self.unit_of_work() as uow:
            row = uow.garden.garden(garden_id, owner_id)
            if row is None:
                raise ProfileNotFound("Garden profile not found")
            return row

    def gardens(self, owner_id, cursor, limit):
        with self.unit_of_work() as uow:
            return uow.garden.gardens(owner_id, cursor, limit)

    def preference(self, profile_id, owner_id):
        with self.unit_of_work() as uow:
            row = uow.garden.preference(profile_id, owner_id, include_weights=True)
            if row is None:
                raise ProfileNotFound("Preference profile not found")
            return dict(row, weights=row["weights"] or {})

    def preferences(self, owner_id, garden_id, cursor, limit):
        with self.unit_of_work() as uow:
            if garden_id is not None and uow.garden.garden(garden_id, owner_id) is None:
                raise ProfileNotFound("Garden profile not found")
            rows = uow.garden.preferences(owner_id, garden_id, cursor, limit)
            return [dict(row, weights=row["weights"] or {}) for row in rows]

    @staticmethod
    def _check_version(row, expected):
        if row is None:
            raise ProfileNotFound("Profile not found")
        if row["version"] != expected:
            raise ProfileConflict("The profile has changed")

    @staticmethod
    def _emit(cmd, uow, name, row):
        uow.add_event(Event(
            name, row["id"], row["version"],
            {"id": str(row["id"]), "archived": row["archived"]},
            cmd.correlation_id, cmd.command_id,
        ))
