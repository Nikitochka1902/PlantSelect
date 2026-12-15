from sqlalchemy import and_, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from plantselect.infrastructure.database import user_roles, users
from plantselect.modules.assessment.schema import (
    assessments, criteria, items, members, panels, revisions, scales, sets, terms,
)


class SqlAssessmentRepository:
    def __init__(self, session):
        self.session = session

    def scale(self, scale_id):
        return self.session.execute(select(scales).where(scales.c.id == scale_id)).mappings().one_or_none()

    def scales(self, purpose, cursor, limit):
        query = select(scales).order_by(scales.c.id).limit(limit)
        if purpose:
            query = query.where(scales.c.purpose == purpose)
        if cursor:
            query = query.where(scales.c.id > cursor)
        rows = self.session.execute(query).mappings().all()
        return [dict(row, terms=self.terms(row["id"])) for row in rows]

    def baseline_weight_scale_id(self):
        return self.session.scalar(select(scales.c.id).where(
            scales.c.code == "VIKOR_WEIGHT", scales.c.version == 1,
        ))

    def terms(self, scale_id):
        return self.session.execute(select(terms).where(
            terms.c.scale_id == scale_id
        ).order_by(terms.c.ordinal)).mappings().all()

    def term(self, scale_id, code):
        return self.session.execute(select(terms).where(
            terms.c.scale_id == scale_id, terms.c.code == code,
        )).mappings().one_or_none()

    def baseline(self):
        return self.session.execute(select(criteria).where(
            criteria.c.version == 1
        ).order_by(func.length(criteria.c.code), criteria.c.code)).mappings().all()

    def publish_scale(self, scale_id, code, purpose, entries):
        previous = self.session.execute(select(scales).where(scales.c.code == code)
                                        .order_by(scales.c.version.desc()).limit(1)).mappings().one_or_none()
        if previous is not None and previous["purpose"] != purpose:
            return None
        version = previous["version"] + 1 if previous else 1
        scale = self.session.execute(insert(scales).values(
            id=scale_id, code=code, version=version, purpose=purpose,
        ).returning(scales)).mappings().one()
        self.session.execute(insert(terms), [
            dict(entry, scale_id=scale_id, ordinal=ordinal) for ordinal, entry in enumerate(entries)
        ])
        return dict(scale, terms=self.terms(scale_id))

    def rated_variant(self, baseline, scale_id, new_id):
        existing = self.session.scalar(select(criteria.c.id).where(
            criteria.c.code == baseline["code"], criteria.c.assessment_scale_id == scale_id,
        ))
        if existing is not None:
            return existing
        latest = self.session.scalar(select(func.max(criteria.c.version)).where(
            criteria.c.code == baseline["code"],
        ))
        return self.session.scalar(insert(criteria).values(
            **dict(baseline, id=new_id, version=latest + 1, assessment_scale_id=scale_id),
        ).returning(criteria.c.id))

    def active_experts(self, panel_id=None, expert_ids=None):
        query = select(users.c.id).join(user_roles).where(users.c.active, user_roles.c.role_code == "EXPERT")
        if panel_id:
            query = query.join(members, members.c.user_id == users.c.id).where(members.c.panel_id == panel_id)
        if expert_ids is not None:
            query = query.where(users.c.id.in_(expert_ids))
        return set(self.session.scalars(query))

    def get_set(self, set_id, *, lock=False):
        query = select(sets).where(sets.c.id == set_id)
        return self.session.execute(query.with_for_update(read=True) if lock else query).mappings().one_or_none()

    def set_criteria(self, set_id):
        return self.session.execute(select(criteria, items.c.default_term_code).join(
            items, criteria.c.id == items.c.criterion_id
        ).where(items.c.set_id == set_id).order_by(items.c.position)).mappings().all()

    def sets(self, category, provenance, cursor, limit):
        query = select(sets).where(sets.c.status == "PUBLISHED", sets.c.provenance == provenance)
        if category:
            query = query.where(sets.c.category_id == category)
        if cursor:
            query = query.where(sets.c.id > cursor)
        return self.session.execute(query.order_by(sets.c.id).limit(limit)).mappings().all()

    def publish(self, set_values, expert_ids, criterion_ids):
        panel_id = set_values["panel_id"]
        category_id = set_values["category_id"]
        provenance = set_values["provenance"]
        same_stream = and_(sets.c.category_id == category_id, sets.c.provenance == provenance)
        version = self.session.scalar(select(func.max(sets.c.version)).where(same_stream)) or 0
        self.session.execute(update(sets).where(same_stream, sets.c.status == "PUBLISHED").values(status="RETIRED"))
        self.session.execute(insert(panels).values(id=panel_id, provenance=provenance))
        self.session.execute(insert(members), [{"panel_id": panel_id, "user_id": x} for x in expert_ids])
        row = self.session.execute(insert(sets).values(
            **set_values, version=version + 1, status="PUBLISHED",
        ).returning(sets)).mappings().one()
        self.session.execute(insert(items), [
            {"set_id": row["id"], "criterion_id": criterion_id, "position": position, "default_term_code": "M"}
            for position, criterion_id in enumerate(criterion_ids)
        ])
        return row

    def assessment(self, assessment_id, *, lock=False):
        query = select(assessments).where(assessments.c.id == assessment_id)
        return self.session.execute(query.with_for_update() if lock else query).mappings().one_or_none()

    def create_assessment(self, values):
        return self.session.execute(pg_insert(assessments).values(**values, version=1)
            .on_conflict_do_nothing(index_elements=["set_id", "criterion_id", "plant_id", "expert_id"])
            .returning(assessments)).mappings().one_or_none()

    def revise_assessment(self, assessment_id, version):
        self.session.execute(update(assessments).where(
            assessments.c.id == assessment_id,
        ).values(version=version))

    def add_revision(self, values):
        return self.session.execute(insert(revisions).values(**values).returning(revisions)).mappings().one()

    def history(self, assessment_id):
        return self.session.execute(select(revisions).where(
            revisions.c.assessment_id == assessment_id
        ).order_by(revisions.c.revision)).mappings().all()

    @staticmethod
    def _latest():
        return assessments.join(revisions, and_(
            revisions.c.assessment_id == assessments.c.id,
            revisions.c.revision == assessments.c.version,
        ))

    def page(self, *, cursor, limit, expert_id, plant_id, criterion_id, set_id):
        query = select(assessments, revisions.c.scale_id, revisions.c.term_code, revisions.c.comment,
                       revisions.c.source, revisions.c.provenance, revisions.c.created_at.label("revised_at")
                       ).select_from(self._latest()).order_by(assessments.c.id).limit(limit)
        for column, value in ((assessments.c.expert_id, expert_id), (assessments.c.plant_id, plant_id),
                              (assessments.c.criterion_id, criterion_id), (assessments.c.set_id, set_id)):
            if value is not None:
                query = query.where(column == value)
        if cursor is not None:
            query = query.where(assessments.c.id > cursor)
        return self.session.execute(query).mappings().all()

    def panel_ratings(self, *, set_id, plant_ids, expert_ids, provenance):
        if not plant_ids or not expert_ids:
            return []
        query = select(assessments.c.plant_id, assessments.c.criterion_id,
                       assessments.c.expert_id, assessments.c.id, assessments.c.version,
                       terms.c.ordinal, terms.c.value, revisions.c.scale_id, revisions.c.term_code,
                       revisions.c.source, revisions.c.comment, revisions.c.provenance,
                       revisions.c.created_at.label("revised_at")).select_from(self._latest().join(
            terms, and_(terms.c.scale_id == revisions.c.scale_id, terms.c.code == revisions.c.term_code)
        )).where(assessments.c.set_id == set_id, assessments.c.plant_id.in_(plant_ids),
                 assessments.c.expert_id.in_(expert_ids), revisions.c.provenance == provenance)
        return self.session.execute(query.order_by(assessments.c.plant_id, assessments.c.criterion_id,
                                                   assessments.c.expert_id)).mappings().all()
