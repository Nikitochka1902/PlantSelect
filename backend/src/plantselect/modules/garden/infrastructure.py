from sqlalchemy import case, cast, delete, func, insert, Integer, select, update
from sqlalchemy.exc import IntegrityError

from plantselect.modules.assessment.schema import criteria
from plantselect.modules.garden.domain import ProfileConflict
from plantselect.modules.garden.schema import criterion_preferences, garden_profiles, preference_profiles


class SqlGardenRepository:
    def __init__(self, session):
        self.session = session

    def garden(self, garden_id, owner_id, *, lock=False):
        query = self._owned_gardens(owner_id).where(garden_profiles.c.id == garden_id)
        if lock:
            query = query.with_for_update()
        return self.session.execute(query).mappings().one_or_none()

    def gardens(self, owner_id, cursor, limit):
        query = self._owned_gardens(owner_id).order_by(garden_profiles.c.id).limit(limit)
        if cursor is not None:
            query = query.where(garden_profiles.c.id > cursor)
        return self.session.execute(query).mappings().all()

    @staticmethod
    def _owned_gardens(owner_id):
        return select(garden_profiles).where(
            garden_profiles.c.user_id == owner_id, ~garden_profiles.c.archived,
        )

    def save_garden(self, garden_id, values, *, create):
        if create:
            query = insert(garden_profiles).values(id=garden_id, **values)
        else:
            query = update(garden_profiles).where(garden_profiles.c.id == garden_id).values(**values)
        return self.session.execute(query.returning(garden_profiles)).mappings().one()

    def preference(self, profile_id, owner_id, *, lock=False, include_weights=False):
        query = self._owned_preferences(owner_id).where(preference_profiles.c.id == profile_id)
        if include_weights:
            query = query.add_columns(self._weight_document())
        if lock:
            query = query.with_for_update()
        return self.session.execute(query).mappings().one_or_none()

    def preferences(self, owner_id, garden_id, cursor, limit):
        query = (self._owned_preferences(owner_id).add_columns(self._weight_document())
                 .order_by(preference_profiles.c.id).limit(limit))
        if garden_id is not None:
            query = query.where(preference_profiles.c.garden_id == garden_id)
        if cursor is not None:
            query = query.where(preference_profiles.c.id > cursor)
        return self.session.execute(query).mappings().all()

    @staticmethod
    def _owned_preferences(owner_id):
        return select(preference_profiles).join(garden_profiles).where(
            garden_profiles.c.user_id == owner_id, ~garden_profiles.c.archived,
            ~preference_profiles.c.archived,
        )

    def save_preference(self, profile_id, values, *, create):
        if create:
            query = insert(preference_profiles).values(id=profile_id, **values)
        else:
            query = update(preference_profiles).where(preference_profiles.c.id == profile_id).values(**values)
        try:
            return self.session.execute(query.returning(preference_profiles)).mappings().one()
        except IntegrityError as error:
            if error.orig.diag.constraint_name == "uq_active_preference_garden_name":
                raise ProfileConflict("A preset with this name already exists for the garden") from None
            raise

    def replace_weights(self, profile_id, weights):
        self.session.execute(delete(criterion_preferences).where(criterion_preferences.c.profile_id == profile_id))
        if weights:
            self.session.execute(insert(criterion_preferences), [
                {
                    "profile_id": profile_id,
                    "criterion_id": criterion_id,
                    "term_code": term if term != 0 else None,
                    "zero_weight": term == 0,
                }
                for criterion_id, term in weights.items()
            ])

    def weights(self, profile_id):
        query = select(criterion_preferences.c.term_code, criteria.c.code).join(criteria).where(
            criterion_preferences.c.profile_id == profile_id,
        )
        return {code: term if term is not None else 0 for term, code in self.session.execute(query)}

    @staticmethod
    def _weight_document():
        # Read the profile version and its override map in the same SQL snapshot.
        term = case(
            (criterion_preferences.c.zero_weight, func.to_jsonb(cast(0, Integer))),
            else_=func.to_jsonb(criterion_preferences.c.term_code),
        )
        query = select(func.jsonb_object_agg(criteria.c.code, term)).select_from(
            criterion_preferences.join(criteria)
        ).where(criterion_preferences.c.profile_id == preference_profiles.c.id).correlate(preference_profiles)
        return query.scalar_subquery().label("weights")