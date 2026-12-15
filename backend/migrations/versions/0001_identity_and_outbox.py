""" identity and outbox """

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('outbox_messages',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('event_type', sa.Text(), nullable=False),
        sa.Column('event_version', sa.Integer(), nullable=False),
        sa.Column('aggregate_id', sa.Uuid(), nullable=False),
        sa.Column('aggregate_version', sa.Integer(), nullable=False),
        sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('correlation_id', sa.Uuid(), nullable=False),
        sa.Column('causation_id', sa.Uuid(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('next_attempt_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.CheckConstraint('attempts >= 0', name='ck_outbox_attempts'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_outbox_pending', 'outbox_messages', ['next_attempt_at'], unique=False, postgresql_where=sa.text('processed_at IS NULL'))
    op.create_table('roles',
        sa.Column('code', sa.Text(), nullable=False),
        sa.CheckConstraint("code IN ('BUYER', 'EXPERT', 'ADMIN')", name='ck_roles_code'),
        sa.PrimaryKeyConstraint('code')
    )
    op.create_table('users',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('email', sa.Text(), nullable=False),
        sa.Column('password_hash', sa.Text(), nullable=False),
        sa.Column('active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('email = lower(email)', name='ck_users_email_lower'),
        sa.CheckConstraint('version > 0', name='ck_users_version_positive'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email')
    )
    op.create_table('auth_sessions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('token_hash', sa.Text(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash')
    )
    op.create_index(op.f('ix_auth_sessions_expires_at'), 'auth_sessions', ['expires_at'], unique=False)
    op.create_index(op.f('ix_auth_sessions_user_id'), 'auth_sessions', ['user_id'], unique=False)
    op.create_table('handled_messages',
        sa.Column('handler', sa.Text(), nullable=False),
        sa.Column('message_id', sa.Uuid(), nullable=False),
        sa.Column('handled_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['message_id'], ['outbox_messages.id'], ),
        sa.PrimaryKeyConstraint('handler', 'message_id')
    )
    op.create_index(op.f('ix_handled_messages_message_id'), 'handled_messages', ['message_id'], unique=False)
    op.create_table('user_roles',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('role_code', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['role_code'], ['roles.code'], ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('user_id', 'role_code')
    )
    op.create_index(op.f('ix_user_roles_role_code'), 'user_roles', ['role_code'], unique=False)
    op.bulk_insert(sa.table('roles', sa.column('code', sa.Text())), [
        {'code': 'BUYER'}, {'code': 'EXPERT'}, {'code': 'ADMIN'},
    ])


def downgrade():
    op.drop_index(op.f('ix_user_roles_role_code'), table_name='user_roles')
    op.drop_table('user_roles')
    op.drop_index(op.f('ix_handled_messages_message_id'), table_name='handled_messages')
    op.drop_table('handled_messages')
    op.drop_index(op.f('ix_auth_sessions_user_id'), table_name='auth_sessions')
    op.drop_index(op.f('ix_auth_sessions_expires_at'), table_name='auth_sessions')
    op.drop_table('auth_sessions')
    op.drop_table('users')
    op.drop_table('roles')
    op.drop_index('ix_outbox_pending', table_name='outbox_messages', postgresql_where=sa.text('processed_at IS NULL'))
    op.drop_table('outbox_messages')
