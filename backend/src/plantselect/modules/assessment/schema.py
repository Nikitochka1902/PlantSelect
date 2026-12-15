from sqlalchemy import (
    CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    Integer, Numeric, Table, Text, UniqueConstraint, Uuid, func, text,
)
from sqlalchemy.dialects.postgresql import ARRAY

from plantselect.infrastructure.database import metadata


scales = Table(
    "linguistic_scales", metadata,
    Column("id", Uuid, primary_key=True),
    Column("code", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("purpose", Text, nullable=False),
    CheckConstraint("purpose IN ('RATING', 'WEIGHT') AND version > 0", name="ck_scale"),
    UniqueConstraint("code", "version"),
)
terms = Table(
    "linguistic_terms", metadata,
    Column("scale_id", ForeignKey("linguistic_scales.id"), primary_key=True),
    Column("code", Text, primary_key=True),
    Column("ordinal", Integer, nullable=False),
    Column("value", ARRAY(Numeric(8, 6), dimensions=1), nullable=False),
    CheckConstraint(
        "ordinal >= 0 AND array_ndims(value) = 1 AND array_lower(value, 1) = 1 "
        "AND cardinality(value) = 4 AND value[1] IS NOT NULL AND value[2] IS NOT NULL "
        "AND value[3] IS NOT NULL AND value[4] IS NOT NULL AND 0 <= value[1] "
        "AND value[1] <= value[2] AND value[2] <= value[3] "
        "AND value[3] <= value[4] AND value[4] <= 1",
        name="ck_term_trapezoid",
    ),
    UniqueConstraint("scale_id", "ordinal"),
)
criteria = Table(
    "criteria", metadata,
    Column("id", Uuid, primary_key=True),
    Column("code", Text, nullable=False),
    Column("version", Integer, nullable=False),
    Column("name", Text, nullable=False),
    Column("direction", Text, nullable=False),
    Column("source_kind", Text, nullable=False),
    Column("unit", Text),
    Column("assessment_scale_id", ForeignKey("linguistic_scales.id"), index=True),
    UniqueConstraint("code", "version"),
    CheckConstraint(
        "version > 0 AND direction IN ('MIN', 'MAX') AND "
        "source_kind IN ('EXACT', 'INTERVAL', 'EXPERT', 'MATCH') AND "
        "((source_kind = 'EXPERT') = (assessment_scale_id IS NOT NULL))", name="ck_criterion",
    ),
)
panels = Table(
    "expert_panels", metadata,
    Column("id", Uuid, primary_key=True),
    Column("provenance", Text, nullable=False),
    CheckConstraint("provenance IN ('REAL', 'DEMO')", name="ck_panel_provenance"),
)
members = Table(
    "expert_panel_members", metadata,
    Column("panel_id", ForeignKey("expert_panels.id"), primary_key=True),
    Column("user_id", ForeignKey("users.id"), primary_key=True, index=True),
)
sets = Table(
    "criterion_sets", metadata,
    Column("id", Uuid, primary_key=True),
    Column("category_id", ForeignKey("plant_categories.id"), nullable=False, index=True),
    Column("version", Integer, nullable=False),
    Column("status", Text, nullable=False),
    Column("provenance", Text, nullable=False),
    Column("panel_id", ForeignKey("expert_panels.id"), nullable=False, unique=True),
    Column("weight_scale_id", ForeignKey("linguistic_scales.id"), nullable=False, index=True),
    CheckConstraint("version > 0 AND status IN ('PUBLISHED', 'RETIRED')", name="ck_set_status"),
    CheckConstraint("provenance IN ('REAL', 'DEMO')", name="ck_set_provenance"),
    UniqueConstraint("category_id", "provenance", "version"),
)
Index(
    "uq_set_published", sets.c.category_id, sets.c.provenance, unique=True,
    postgresql_where=sets.c.status == "PUBLISHED",
)
items = Table(
    "criterion_set_items", metadata,
    Column("set_id", ForeignKey("criterion_sets.id"), primary_key=True),
    Column("criterion_id", ForeignKey("criteria.id"), primary_key=True, index=True),
    Column("position", Integer, nullable=False),
    Column("default_term_code", Text, nullable=False),
    UniqueConstraint("set_id", "position"),
    CheckConstraint("position >= 0", name="ck_set_position"),
)
assessments = Table(
    "expert_assessments", metadata,
    Column("id", Uuid, primary_key=True),
    Column("set_id", Uuid, nullable=False),
    Column("criterion_id", Uuid, nullable=False, index=True),
    Column("plant_id", ForeignKey("plants.id"), nullable=False, index=True),
    Column("expert_id", ForeignKey("users.id"), nullable=False, index=True),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(["set_id", "criterion_id"], ["criterion_set_items.set_id", "criterion_set_items.criterion_id"]),
    UniqueConstraint("set_id", "criterion_id", "plant_id", "expert_id"),
    CheckConstraint("version > 0", name="ck_assessment_version"),
)
revisions = Table(
    "assessment_revisions", metadata,
    Column("assessment_id", ForeignKey("expert_assessments.id"), primary_key=True),
    Column("revision", Integer, primary_key=True),
    Column("scale_id", Uuid, nullable=False),
    Column("term_code", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("comment", Text, nullable=False),
    Column("provenance", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(["scale_id", "term_code"], ["linguistic_terms.scale_id", "linguistic_terms.code"]),
    CheckConstraint("revision > 0 AND provenance IN ('REAL', 'DEMO')", name="ck_revision"),
)
