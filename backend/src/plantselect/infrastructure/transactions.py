import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import SQLAlchemyError

from plantselect.infrastructure.database import handled_messages, outbox_messages
from plantselect.modules.catalog.infrastructure import SqlCatalogRepository
from plantselect.modules.assessment.infrastructure import SqlAssessmentRepository
from plantselect.modules.decision.infrastructure import SqlRecommendationRepository
from plantselect.modules.garden.infrastructure import SqlGardenRepository
from plantselect.modules.identity.infrastructure import SqlIdentityRepository


logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


class SqlUnitOfWork:
    def __init__(self, sessions):
        self.sessions = sessions

    def __enter__(self):
        self.session = self.sessions()
        self.identity = SqlIdentityRepository(self.session)
        self.garden = SqlGardenRepository(self.session)
        self.recommendations = SqlRecommendationRepository(self.session)
        self.catalog = SqlCatalogRepository(self.session)
        self.assessments = SqlAssessmentRepository(self.session)
        self.event_ids = []
        return self

    def add_event(self, event):
        self.session.execute(insert(outbox_messages).values(**asdict(event)))
        self.event_ids.append(event.id)

    def commit(self):
        self.session.commit()
        return tuple(self.event_ids)

    def __exit__(self, exc_type, exc_value, traceback):
        self.session.close()


@dataclass(frozen=True)
class Subscription:
    key: str
    handler: Callable


class OutboxDispatcher:
    def __init__(self, sessions):
        self.sessions = sessions
        self.subscribers: dict[tuple[str, int], dict[str, Subscription]] = {}

    def subscribe(self, event_type, version, key, handler):
        subscribers = self.subscribers.setdefault((event_type, version), {})
        if key in subscribers:
            raise ValueError(f"Duplicate subscriber: {key}")
        subscribers[key] = Subscription(key, handler)

    def deliver_after_commit(self, ids):
        for event_id in ids:
            try:
                self.deliver_one(event_id)
            except SQLAlchemyError:
                logger.warning("Outbox delivery deferred for %s", event_id)

    def deliver_one(self, event_id: UUID | None = None) -> bool:
        with self.sessions.begin() as session:
            query = select(outbox_messages).where(
                outbox_messages.c.processed_at.is_(None),
                outbox_messages.c.attempts < MAX_ATTEMPTS,
                outbox_messages.c.next_attempt_at <= func.now(),
            )
            if event_id is not None:
                query = query.where(outbox_messages.c.id == event_id)
            event = session.execute(query.order_by(
                outbox_messages.c.next_attempt_at, outbox_messages.c.created_at,
                outbox_messages.c.id,
            ).limit(1).with_for_update(skip_locked=True)).one_or_none()
            if event is None:
                return False

            failure = self._dispatch(session, event)
            replacement = {"processed_at": func.now(), "last_error": None}
            if failure is not None:
                attempts = event.attempts + 1
                replacement = {
                    "attempts": attempts,
                    "last_error": failure,
                    "next_attempt_at": datetime.now(timezone.utc) + timedelta(seconds=2**attempts),
                }
            session.execute(update(outbox_messages).where(
                outbox_messages.c.id == event.id
            ).values(**replacement))
            return True

    def _dispatch(self, session, event):
        failure = None
        for subscription in self.subscribers.get((event.event_type, event.event_version), {}).values():
            if session.scalar(select(handled_messages.c.message_id).where(
                handled_messages.c.handler == subscription.key,
                handled_messages.c.message_id == event.id,
            )) is not None:
                continue
            try:
                with session.begin_nested():
                    subscription.handler(event, session)
                    session.execute(insert(handled_messages).values(
                        handler=subscription.key, message_id=event.id,
                    ))
            except Exception:
                failure = subscription.key
                logger.warning("Outbox subscriber %s failed for %s", failure, event.id)
        return failure

    def retry_failed(self, event_id):
        with self.sessions.begin() as session:
            return session.scalar(update(outbox_messages).where(
                outbox_messages.c.id == event_id, outbox_messages.c.processed_at.is_(None),
                outbox_messages.c.attempts >= MAX_ATTEMPTS,
            ).values(attempts=0, next_attempt_at=func.now(), last_error=None)
              .returning(outbox_messages.c.id)) is not None
