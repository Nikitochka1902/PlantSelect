""" garden profiles and decision sessions """

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('decision_sessions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('owner_id', sa.Uuid(), nullable=True),
        sa.Column('guest_token_hash', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('outcome', sa.Text(), nullable=False),
        sa.Column('engine_version', sa.Text(), nullable=False),
        sa.Column('snapshot_version', sa.Integer(), nullable=False),
        sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('snapshot_hash', sa.Text(), nullable=False),
        sa.Column('result', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('client_request_key', sa.Text(), nullable=True),
        sa.Column('request_hash', sa.Text(), nullable=True),
        sa.Column('replayed_from', sa.Uuid(), nullable=True),
        sa.Column('replay_source', sa.Text(), nullable=True),
        sa.CheckConstraint("(replayed_from IS NULL AND replay_source IS NULL) OR (owner_id IS NOT NULL AND replayed_from IS NOT NULL AND replay_source IS NOT NULL AND replay_source IN ('SNAPSHOT', 'LIVE'))", name='ck_decision_replay'),
        sa.CheckConstraint("outcome IN ('EMPTY', 'SINGLE', 'RANKED')", name='ck_decision_outcome'),
        sa.CheckConstraint('(client_request_key IS NULL AND request_hash IS NULL) OR (owner_id IS NOT NULL AND client_request_key IS NOT NULL AND request_hash IS NOT NULL)', name='ck_decision_idempotency'),
        sa.CheckConstraint('(owner_id IS NOT NULL AND guest_token_hash IS NULL AND expires_at IS NULL) OR (owner_id IS NULL AND guest_token_hash IS NOT NULL AND expires_at IS NOT NULL)', name='ck_decision_access'),
        sa.CheckConstraint('snapshot_version > 0', name='ck_decision_snapshot_version'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['replayed_from'], ['decision_sessions.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_decision_guest_expiry', 'decision_sessions', ['expires_at'], unique=False, postgresql_where=sa.text('expires_at IS NOT NULL'))
    op.create_index('ix_decision_history', 'decision_sessions', ['owner_id', sa.literal_column('started_at DESC'), sa.literal_column('id DESC')], unique=False)
    op.create_index(op.f('ix_decision_sessions_replayed_from'), 'decision_sessions', ['replayed_from'], unique=False)
    op.create_index('uq_decision_request_key', 'decision_sessions', ['owner_id', 'client_request_key'], unique=True, postgresql_where=sa.text('client_request_key IS NOT NULL'))
    op.create_table('garden_profiles',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('region_code', sa.Text(), nullable=True),
        sa.Column('climate_zone', sa.Text(), nullable=True),
        sa.Column('winter_min', sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column('light_code', sa.Text(), nullable=True),
        sa.Column('soil_code', sa.Text(), nullable=True),
        sa.Column('ph', sa.Numeric(precision=4, scale=2), nullable=True),
        sa.Column('moisture_code', sa.Text(), nullable=True),
        sa.Column('area', sa.Numeric(precision=13, scale=3), nullable=True),
        sa.Column('height_limit', sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column('width_limit', sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column('archived', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.CheckConstraint("area > 0 AND area <> 'NaN'::numeric", name='ck_garden_area'),
        sa.CheckConstraint("height_limit > 0 AND height_limit <> 'NaN'::numeric", name='ck_garden_height_limit'),
        sa.CheckConstraint("light_code IN ('SUN', 'PARTIAL_SHADE', 'SHADE')", name='ck_garden_light'),
        sa.CheckConstraint("width_limit > 0 AND width_limit <> 'NaN'::numeric", name='ck_garden_width_limit'),
        sa.CheckConstraint('length(btrim(name)) BETWEEN 1 AND 100 AND version > 0', name='ck_garden_profile'),
        sa.CheckConstraint('ph BETWEEN 0 AND 14', name='ck_garden_ph'),
        sa.CheckConstraint('winter_min BETWEEN -80 AND 20', name='ck_garden_winter_min'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_garden_profiles_owner_page', 'garden_profiles', ['user_id', 'id'], unique=False, postgresql_where=sa.text('NOT archived'))
    op.create_table('preference_profiles',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('garden_id', sa.Uuid(), nullable=False),
        sa.Column('set_id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('settings', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('archived', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.CheckConstraint("jsonb_typeof(settings) = 'object'", name='ck_preference_settings'),
        sa.CheckConstraint('length(btrim(name)) BETWEEN 1 AND 100 AND version > 0', name='ck_preference_profile'),
        sa.ForeignKeyConstraint(['garden_id'], ['garden_profiles.id'], ),
        sa.ForeignKeyConstraint(['set_id'], ['criterion_sets.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_preference_profiles_garden_id'), 'preference_profiles', ['garden_id'], unique=False)
    op.create_index(op.f('ix_preference_profiles_set_id'), 'preference_profiles', ['set_id'], unique=False)
    op.create_index('uq_active_preference_garden_name', 'preference_profiles', ['garden_id', 'name'], unique=True, postgresql_where=sa.text('NOT archived'))
    op.create_table('criterion_preferences',
        sa.Column('profile_id', sa.Uuid(), nullable=False),
        sa.Column('criterion_id', sa.Uuid(), nullable=False),
        sa.Column('term_code', sa.Text(), nullable=True),
        sa.Column('zero_weight', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.CheckConstraint('zero_weight = (term_code IS NULL)', name='ck_preference_weight_choice'),
        sa.ForeignKeyConstraint(['criterion_id'], ['criteria.id'], ),
        sa.ForeignKeyConstraint(['profile_id'], ['preference_profiles.id'], ),
        sa.PrimaryKeyConstraint('profile_id', 'criterion_id')
    )
    op.create_index(op.f('ix_criterion_preferences_criterion_id'), 'criterion_preferences', ['criterion_id'], unique=False)


def downgrade():
    op.drop_index(op.f('ix_criterion_preferences_criterion_id'), table_name='criterion_preferences')
    op.drop_table('criterion_preferences')
    op.drop_index('uq_active_preference_garden_name', table_name='preference_profiles', postgresql_where=sa.text('NOT archived'))
    op.drop_index(op.f('ix_preference_profiles_set_id'), table_name='preference_profiles')
    op.drop_index(op.f('ix_preference_profiles_garden_id'), table_name='preference_profiles')
    op.drop_table('preference_profiles')
    op.drop_index('ix_garden_profiles_owner_page', table_name='garden_profiles', postgresql_where=sa.text('NOT archived'))
    op.drop_table('garden_profiles')
    op.drop_index('uq_decision_request_key', table_name='decision_sessions', postgresql_where=sa.text('client_request_key IS NOT NULL'))
    op.drop_index(op.f('ix_decision_sessions_replayed_from'), table_name='decision_sessions')
    op.drop_index('ix_decision_history', table_name='decision_sessions')
    op.drop_index('ix_decision_guest_expiry', table_name='decision_sessions', postgresql_where=sa.text('expires_at IS NOT NULL'))
    op.drop_table('decision_sessions')
