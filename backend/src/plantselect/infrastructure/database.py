from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer,
    MetaData, Table, Text, Uuid, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB


metadata = MetaData()
users = Table(
    "users", metadata,
    Column("id", Uuid, primary_key=True),
    Column("email", Text, nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    Column("version", Integer, nullable=False, server_default=text("1")),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("email = lower(email)", name="ck_users_email_lower"),
    CheckConstraint("version > 0", name="ck_users_version_positive"),
)
roles = Table(
    "roles", metadata,
    Column("code", Text, primary_key=True),
    CheckConstraint("code IN ('BUYER', 'EXPERT', 'ADMIN')", name="ck_roles_code"),
)
user_roles = Table(
    "user_roles", metadata,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("role_code", ForeignKey("roles.code"), primary_key=True, index=True),
)
auth_sessions = Table(
    "auth_sessions", metadata,
    Column("id", Uuid, primary_key=True),
    Column("user_id", ForeignKey("users.id"), nullable=False, index=True),
    Column("token_hash", Text, nullable=False, unique=True),
    Column("expires_at", DateTime(timezone=True), nullable=False, index=True),
    Column("revoked_at", DateTime(timezone=True)),
)
outbox_messages = Table(
    "outbox_messages", metadata,
    Column("id", Uuid, primary_key=True),
    Column("event_type", Text, nullable=False),
    Column("event_version", Integer, nullable=False),
    Column("aggregate_id", Uuid, nullable=False),
    Column("aggregate_version", Integer, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("correlation_id", Uuid, nullable=False),
    Column("causation_id", Uuid, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("attempts", Integer, nullable=False, server_default=text("0")),
    Column("next_attempt_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("processed_at", DateTime(timezone=True)),
    Column("last_error", Text),
    CheckConstraint("attempts >= 0", name="ck_outbox_attempts"),
)
Index(
    "ix_outbox_pending", outbox_messages.c.next_attempt_at,
    postgresql_where=outbox_messages.c.processed_at.is_(None),
)
handled_messages = Table(
    "handled_messages", metadata,
    Column("handler", Text, primary_key=True),
    Column("message_id", ForeignKey("outbox_messages.id"), primary_key=True, index=True),
    Column("handled_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
