""" catalog and expert assessments """

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('expert_panels',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('provenance', sa.Text(), nullable=False),
        sa.CheckConstraint("provenance IN ('REAL', 'DEMO')", name='ck_panel_provenance'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('linguistic_scales',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.Text(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('purpose', sa.Text(), nullable=False),
        sa.CheckConstraint("purpose IN ('RATING', 'WEIGHT') AND version > 0", name='ck_scale'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', 'version')
    )
    op.create_table('plant_categories',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.Text(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('active', sa.Boolean(), server_default=sa.text('true'), nullable=False),
        sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.CheckConstraint('version > 0', name='ck_category_version'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code')
    )
    op.create_table('criteria',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.Text(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('direction', sa.Text(), nullable=False),
        sa.Column('source_kind', sa.Text(), nullable=False),
        sa.Column('unit', sa.Text(), nullable=True),
        sa.Column('assessment_scale_id', sa.Uuid(), nullable=True),
        sa.CheckConstraint("version > 0 AND direction IN ('MIN', 'MAX') AND source_kind IN ('EXACT', 'INTERVAL', 'EXPERT', 'MATCH') AND ((source_kind = 'EXPERT') = (assessment_scale_id IS NOT NULL))", name='ck_criterion'),
        sa.ForeignKeyConstraint(['assessment_scale_id'], ['linguistic_scales.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', 'version')
    )
    op.create_index(op.f('ix_criteria_assessment_scale_id'), 'criteria', ['assessment_scale_id'], unique=False)
    op.create_table('criterion_sets',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('category_id', sa.Uuid(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('provenance', sa.Text(), nullable=False),
        sa.Column('panel_id', sa.Uuid(), nullable=False),
        sa.Column('weight_scale_id', sa.Uuid(), nullable=False),
        sa.CheckConstraint("provenance IN ('REAL', 'DEMO')", name='ck_set_provenance'),
        sa.CheckConstraint("version > 0 AND status IN ('PUBLISHED', 'RETIRED')", name='ck_set_status'),
        sa.ForeignKeyConstraint(['category_id'], ['plant_categories.id'], ),
        sa.ForeignKeyConstraint(['panel_id'], ['expert_panels.id'], ),
        sa.ForeignKeyConstraint(['weight_scale_id'], ['linguistic_scales.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('category_id', 'provenance', 'version'),
        sa.UniqueConstraint('panel_id')
    )
    op.create_index(op.f('ix_criterion_sets_category_id'), 'criterion_sets', ['category_id'], unique=False)
    op.create_index(op.f('ix_criterion_sets_weight_scale_id'), 'criterion_sets', ['weight_scale_id'], unique=False)
    op.create_index('uq_set_published', 'criterion_sets', ['category_id', 'provenance'], unique=True, postgresql_where=sa.text("status = 'PUBLISHED'"))
    op.create_table('expert_panel_members',
        sa.Column('panel_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(['panel_id'], ['expert_panels.id'], ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
        sa.PrimaryKeyConstraint('panel_id', 'user_id')
    )
    op.create_index(op.f('ix_expert_panel_members_user_id'), 'expert_panel_members', ['user_id'], unique=False)
    op.create_table('linguistic_terms',
        sa.Column('scale_id', sa.Uuid(), nullable=False),
        sa.Column('code', sa.Text(), nullable=False),
        sa.Column('ordinal', sa.Integer(), nullable=False),
        sa.Column('value', postgresql.ARRAY(sa.Numeric(precision=8, scale=6), dimensions=1), nullable=False),
        sa.CheckConstraint('ordinal >= 0 AND array_ndims(value) = 1 AND array_lower(value, 1) = 1 AND cardinality(value) = 4 AND value[1] IS NOT NULL AND value[2] IS NOT NULL AND value[3] IS NOT NULL AND value[4] IS NOT NULL AND 0 <= value[1] AND value[1] <= value[2] AND value[2] <= value[3] AND value[3] <= value[4] AND value[4] <= 1', name='ck_term_trapezoid'),
        sa.ForeignKeyConstraint(['scale_id'], ['linguistic_scales.id'], ),
        sa.PrimaryKeyConstraint('scale_id', 'code'),
        sa.UniqueConstraint('scale_id', 'ordinal')
    )
    op.create_table('plants',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('category_id', sa.Uuid(), nullable=False),
        sa.Column('species', sa.Text(), nullable=False),
        sa.Column('cultivar', sa.Text(), nullable=False),
        sa.Column('trade_name', sa.Text(), nullable=True),
        sa.Column('source', sa.Text(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.CheckConstraint("status IN ('DRAFT', 'ACTIVE', 'ARCHIVED')", name='ck_plant_status'),
        sa.CheckConstraint('version > 0', name='ck_plant_version'),
        sa.ForeignKeyConstraint(['category_id'], ['plant_categories.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_plants_category_id'), 'plants', ['category_id'], unique=False)
    op.create_index('uq_plant_species_cultivar', 'plants', [sa.literal_column('lower(species)'), sa.literal_column('lower(cultivar)')], unique=True)
    op.create_table('criterion_set_items',
        sa.Column('set_id', sa.Uuid(), nullable=False),
        sa.Column('criterion_id', sa.Uuid(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('default_term_code', sa.Text(), nullable=False),
        sa.CheckConstraint('position >= 0', name='ck_set_position'),
        sa.ForeignKeyConstraint(['criterion_id'], ['criteria.id'], ),
        sa.ForeignKeyConstraint(['set_id'], ['criterion_sets.id'], ),
        sa.PrimaryKeyConstraint('set_id', 'criterion_id'),
        sa.UniqueConstraint('set_id', 'position')
    )
    op.create_index(op.f('ix_criterion_set_items_criterion_id'), 'criterion_set_items', ['criterion_id'], unique=False)
    op.create_table('plant_characteristics',
        sa.Column('plant_id', sa.Uuid(), nullable=False),
        sa.Column('source', sa.Text(), nullable=False),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('height_min', sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column('height_max', sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column('width_min', sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column('width_max', sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column('winter_low', sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column('winter_high', sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column('bloom_days_low', sa.Integer(), nullable=True),
        sa.Column('bloom_days_high', sa.Integer(), nullable=True),
        sa.Column('effect_years_low', sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column('effect_years_high', sa.Numeric(precision=8, scale=3), nullable=True),
        sa.Column('site_constraints', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint('(bloom_days_low IS NULL AND bloom_days_high IS NULL) OR (bloom_days_low IS NOT NULL AND bloom_days_high IS NOT NULL AND bloom_days_low >= 0 AND bloom_days_low <= bloom_days_high AND bloom_days_high <= 366)', name='ck_characteristic_bloom_days_low'),
        sa.CheckConstraint('(effect_years_low IS NULL AND effect_years_high IS NULL) OR (effect_years_low IS NOT NULL AND effect_years_high IS NOT NULL AND effect_years_low >= 0 AND effect_years_low <= effect_years_high AND effect_years_high <= 99999)', name='ck_characteristic_effect_years_low'),
        sa.CheckConstraint('(height_min IS NULL AND height_max IS NULL) OR (height_min IS NOT NULL AND height_max IS NOT NULL AND height_min >= 0.001 AND height_min <= height_max AND height_max <= 99999)', name='ck_characteristic_height_min'),
        sa.CheckConstraint('(width_min IS NULL AND width_max IS NULL) OR (width_min IS NOT NULL AND width_max IS NOT NULL AND width_min >= 0.001 AND width_min <= width_max AND width_max <= 99999)', name='ck_characteristic_width_min'),
        sa.CheckConstraint('(winter_low IS NULL AND winter_high IS NULL) OR (winter_low IS NOT NULL AND winter_high IS NOT NULL AND winter_low >= -80 AND winter_low <= winter_high AND winter_high <= 20)', name='ck_characteristic_winter_low'),
        sa.ForeignKeyConstraint(['plant_id'], ['plants.id'], ),
        sa.PrimaryKeyConstraint('plant_id')
    )
    op.create_table('plant_images',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('plant_id', sa.Uuid(), nullable=False),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column('alt', sa.Text(), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.CheckConstraint('position >= 0', name='ck_plant_image_position'),
        sa.ForeignKeyConstraint(['plant_id'], ['plants.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('plant_id', 'position')
    )
    op.create_table('plant_offers',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('plant_id', sa.Uuid(), nullable=False),
        sa.Column('sku', sa.Text(), nullable=False),
        sa.Column('class_code', sa.Text(), nullable=False),
        sa.Column('container_l', sa.Numeric(precision=8, scale=3), nullable=False),
        sa.Column('age_group', sa.Text(), nullable=False),
        sa.Column('price', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('available', sa.Boolean(), nullable=False),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('source', sa.Text(), nullable=False),
        sa.CheckConstraint("container_l > 0 AND container_l <> 'NaN'::numeric", name='ck_offer_container'),
        sa.CheckConstraint("price >= 0 AND price <> 'NaN'::numeric", name='ck_offer_price'),
        sa.ForeignKeyConstraint(['plant_id'], ['plants.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('sku')
    )
    op.create_index(op.f('ix_plant_offers_plant_id'), 'plant_offers', ['plant_id'], unique=False)
    op.create_table('expert_assessments',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('set_id', sa.Uuid(), nullable=False),
        sa.Column('criterion_id', sa.Uuid(), nullable=False),
        sa.Column('plant_id', sa.Uuid(), nullable=False),
        sa.Column('expert_id', sa.Uuid(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('version > 0', name='ck_assessment_version'),
        sa.ForeignKeyConstraint(['expert_id'], ['users.id'], ),
        sa.ForeignKeyConstraint(['plant_id'], ['plants.id'], ),
        sa.ForeignKeyConstraint(['set_id', 'criterion_id'], ['criterion_set_items.set_id', 'criterion_set_items.criterion_id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('set_id', 'criterion_id', 'plant_id', 'expert_id')
    )
    op.create_index(op.f('ix_expert_assessments_criterion_id'), 'expert_assessments', ['criterion_id'], unique=False)
    op.create_index(op.f('ix_expert_assessments_expert_id'), 'expert_assessments', ['expert_id'], unique=False)
    op.create_index(op.f('ix_expert_assessments_plant_id'), 'expert_assessments', ['plant_id'], unique=False)
    op.create_table('assessment_revisions',
        sa.Column('assessment_id', sa.Uuid(), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('scale_id', sa.Uuid(), nullable=False),
        sa.Column('term_code', sa.Text(), nullable=False),
        sa.Column('source', sa.Text(), nullable=False),
        sa.Column('comment', sa.Text(), nullable=False),
        sa.Column('provenance', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("revision > 0 AND provenance IN ('REAL', 'DEMO')", name='ck_revision'),
        sa.ForeignKeyConstraint(['assessment_id'], ['expert_assessments.id'], ),
        sa.ForeignKeyConstraint(['scale_id', 'term_code'], ['linguistic_terms.scale_id', 'linguistic_terms.code'], ),
        sa.PrimaryKeyConstraint('assessment_id', 'revision')
    )


def downgrade():
    op.drop_table('assessment_revisions')
    op.drop_index(op.f('ix_expert_assessments_plant_id'), table_name='expert_assessments')
    op.drop_index(op.f('ix_expert_assessments_expert_id'), table_name='expert_assessments')
    op.drop_index(op.f('ix_expert_assessments_criterion_id'), table_name='expert_assessments')
    op.drop_table('expert_assessments')
    op.drop_index(op.f('ix_plant_offers_plant_id'), table_name='plant_offers')
    op.drop_table('plant_offers')
    op.drop_table('plant_images')
    op.drop_table('plant_characteristics')
    op.drop_index(op.f('ix_criterion_set_items_criterion_id'), table_name='criterion_set_items')
    op.drop_table('criterion_set_items')
    op.drop_index('uq_plant_species_cultivar', table_name='plants')
    op.drop_index(op.f('ix_plants_category_id'), table_name='plants')
    op.drop_table('plants')
    op.drop_table('linguistic_terms')
    op.drop_index(op.f('ix_expert_panel_members_user_id'), table_name='expert_panel_members')
    op.drop_table('expert_panel_members')
    op.drop_index('uq_set_published', table_name='criterion_sets', postgresql_where=sa.text("status = 'PUBLISHED'"))
    op.drop_index(op.f('ix_criterion_sets_weight_scale_id'), table_name='criterion_sets')
    op.drop_index(op.f('ix_criterion_sets_category_id'), table_name='criterion_sets')
    op.drop_table('criterion_sets')
    op.drop_index(op.f('ix_criteria_assessment_scale_id'), table_name='criteria')
    op.drop_table('criteria')
    op.drop_table('plant_categories')
    op.drop_table('linguistic_scales')
    op.drop_table('expert_panels')
