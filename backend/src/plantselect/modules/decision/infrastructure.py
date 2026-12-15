from sqlalchemy import delete, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert

from plantselect.modules.decision.schema import decision_sessions as sessions


class SqlRecommendationRepository:
    def __init__(self, session):
        self.session = session

    def add(self, values):
        query = insert(sessions).values(**values).on_conflict_do_nothing(
            index_elements=[sessions.c.owner_id, sessions.c.client_request_key],
            index_where=sessions.c.client_request_key.is_not(None),
        ).returning(sessions)
        return self.session.execute(query).mappings().one_or_none()

    def by_key(self, owner_id, key):
        return self.session.execute(select(sessions).where(
            sessions.c.owner_id == owner_id, sessions.c.client_request_key == key,
        )).mappings().one_or_none()

    def get(self, recommendation_id, *, owner_id=None, guest_token_hash=None):
        grants = []
        if owner_id is not None:
            grants.append(sessions.c.owner_id == owner_id)
        if guest_token_hash is not None:
            grants.append((sessions.c.guest_token_hash == guest_token_hash) &
                          (sessions.c.expires_at > func.now()))
        if not grants:
            return None
        return self.session.execute(select(sessions).where(
            sessions.c.id == recommendation_id, or_(*grants),
        )).mappings().one_or_none()

    def history(self, owner_id, cursor, outcome, limit):
        query = select(
            sessions.c.id, sessions.c.started_at, sessions.c.outcome,
            sessions.c.replayed_from, sessions.c.replay_source,
            sessions.c.result["recommendation"]["provenance"].as_string().label("provenance"),
            sessions.c.result["recommendation"]["setId"].as_string().label("set_id"),
        ).where(sessions.c.owner_id == owner_id)
        if outcome is not None:
            query = query.where(sessions.c.outcome == outcome)
        if cursor is not None:
            query = query.where(tuple_(sessions.c.started_at, sessions.c.id) < (cursor["started_at"], cursor["id"]))
        return self.session.execute(query.order_by(
            sessions.c.started_at.desc(), sessions.c.id.desc(),
        ).limit(limit)).mappings().all()

    def history_cursor(self, owner_id, recommendation_id):
        return self.session.execute(select(sessions.c.id, sessions.c.started_at).where(
            sessions.c.owner_id == owner_id, sessions.c.id == recommendation_id,
        )).mappings().one_or_none()

    def statistics(self):
        return dict(self.session.execute(select(
            sessions.c.outcome, func.count(),
        ).where(or_(sessions.c.expires_at.is_(None), sessions.c.expires_at > func.now()))
            .group_by(sessions.c.outcome)).all())

    def purge_expired(self, limit):
        batch = select(sessions.c.id).where(sessions.c.expires_at <= func.now()).order_by(
            sessions.c.expires_at, sessions.c.id,
        ).limit(limit).with_for_update(skip_locked=True)
        return self.session.execute(delete(sessions).where(sessions.c.id.in_(batch))).rowcount
