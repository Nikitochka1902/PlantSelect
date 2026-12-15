from sqlalchemy import (
    Boolean, CheckConstraint, Column, ForeignKey, Index, Integer, Numeric, Table,
    Text, Uuid, text,
)
from sqlalchemy.dialects.postgresql import JSONB

from plantselect.infrastructure.database import metadata


garden_profiles = Table(
    "garden_profiles", metadata,
    Column("id", Uuid, primary_key=True),
    Column("user_id", ForeignKey("users.id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("region_code", Text),
    Column("climate_zone", Text),
    Column("winter_min", Numeric(6, 2)),
    Column("light_code", Text),
    Column("soil_code", Text),
    Column("ph", Numeric(4, 2)),
    Column("moisture_code", Text),
    Column("area", Numeric(13, 3)),
    Column("height_limit", Numeric(8, 3)),
    Column("width_limit", Numeric(8, 3)),
    Column("archived", Boolean, nullable=False, server_default=text("false")),
    Column("version", Integer, nullable=False, server_default=text("1")),
    CheckConstraint("length(btrim(name)) BETWEEN 1 AND 100 AND version > 0", name="ck_garden_profile"),
    CheckConstraint("winter_min BETWEEN -80 AND 20", name="ck_garden_winter_min"),
    CheckConstraint("ph BETWEEN 0 AND 14", name="ck_garden_ph"),
    CheckConstraint("light_code IN ('SUN', 'PARTIAL_SHADE', 'SHADE')", name="ck_garden_light"),
    *(
        CheckConstraint(
            f"{column} > 0 AND {column} <> 'NaN'::numeric", name=f"ck_garden_{column}",
        )
        for column in ("area", "height_limit", "width_limit")
    ),
)
Index(
    "ix_garden_profiles_owner_page", garden_profiles.c.user_id, garden_profiles.c.id,
    postgresql_where=~garden_profiles.c.archived,
)

preference_profiles = Table(
    "preference_profiles", metadata,
    Column("id", Uuid, primary_key=True),
    Column("garden_id", ForeignKey("garden_profiles.id"), nullable=False, index=True),
    Column("set_id", ForeignKey("criterion_sets.id"), nullable=False, index=True),
    Column("name", Text, nullable=False),
    Column("settings", JSONB, nullable=False),
    Column("archived", Boolean, nullable=False, server_default=text("false")),
    Column("version", Integer, nullable=False, server_default=text("1")),
    CheckConstraint("length(btrim(name)) BETWEEN 1 AND 100 AND version > 0", name="ck_preference_profile"),
    CheckConstraint("jsonb_typeof(settings) = 'object'", name="ck_preference_settings"),
)
Index(
    "uq_active_preference_garden_name", preference_profiles.c.garden_id, preference_profiles.c.name,
    unique=True, postgresql_where=~preference_profiles.c.archived,
)

criterion_preferences = Table(
    "criterion_preferences", metadata,
    Column("profile_id", ForeignKey("preference_profiles.id"), primary_key=True),
    Column("criterion_id", ForeignKey("criteria.id"), primary_key=True, index=True),
    Column("term_code", Text),
    Column("zero_weight", Boolean, nullable=False, server_default=text("false")),
    CheckConstraint("zero_weight = (term_code IS NULL)", name="ck_preference_weight_choice"),
)
