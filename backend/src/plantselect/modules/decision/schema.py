from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, Table, Text,
    Uuid, text,
)
from sqlalchemy.dialects.postgresql import JSONB

from plantselect.infrastructure.database import metadata


decision_sessions = Table(
    "decision_sessions", metadata,
    Column("id", Uuid, primary_key=True),
    Column("owner_id", ForeignKey("users.id")),
    Column("guest_token_hash", Text),
    Column("started_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True)),
    Column("outcome", Text, nullable=False),
    Column("engine_version", Text, nullable=False),
    Column("snapshot_version", Integer, nullable=False),
    Column("snapshot", JSONB, nullable=False),
    Column("snapshot_hash", Text, nullable=False),
    Column("result", JSONB, nullable=False),
    Column("client_request_key", Text),
    Column("request_hash", Text),
    Column("replayed_from", ForeignKey("decision_sessions.id"), index=True),
    Column("replay_source", Text),
    CheckConstraint(
        "(owner_id IS NOT NULL AND guest_token_hash IS NULL AND expires_at IS NULL)"
        " OR (owner_id IS NULL AND guest_token_hash IS NOT NULL AND expires_at IS NOT NULL)",
        name="ck_decision_access",
    ),
    CheckConstraint("outcome IN ('EMPTY', 'SINGLE', 'RANKED')", name="ck_decision_outcome"),
    CheckConstraint("snapshot_version > 0", name="ck_decision_snapshot_version"),
    CheckConstraint(
        "(client_request_key IS NULL AND request_hash IS NULL) OR "
        "(owner_id IS NOT NULL AND client_request_key IS NOT NULL AND request_hash IS NOT NULL)",
        name="ck_decision_idempotency",
    ),
    CheckConstraint(
        "(replayed_from IS NULL AND replay_source IS NULL) OR "
        "(owner_id IS NOT NULL AND replayed_from IS NOT NULL AND replay_source IS NOT NULL "
        "AND replay_source IN ('SNAPSHOT', 'LIVE'))",
        name="ck_decision_replay",
    ),
)
Index(
    "uq_decision_request_key", decision_sessions.c.owner_id, decision_sessions.c.client_request_key,
    unique=True, postgresql_where=text("client_request_key IS NOT NULL"),
)
Index(
    "ix_decision_history", decision_sessions.c.owner_id, decision_sessions.c.started_at.desc(),
    decision_sessions.c.id.desc(),
)
Index("ix_decision_guest_expiry", decision_sessions.c.expires_at, postgresql_where=text("expires_at IS NOT NULL"))
