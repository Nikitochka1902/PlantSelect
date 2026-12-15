from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer,
    Numeric, Table, Text, UniqueConstraint, Uuid, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB

from plantselect.infrastructure.database import metadata


categories = Table(
    "plant_categories", metadata,
    Column("id", Uuid, primary_key=True),
    Column("code", Text, nullable=False, unique=True),
    Column("name", Text, nullable=False),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    Column("version", Integer, nullable=False, server_default=text("1")),
    CheckConstraint("version > 0", name="ck_category_version"),
)
plants = Table(
    "plants", metadata,
    Column("id", Uuid, primary_key=True),
    Column("category_id", ForeignKey("plant_categories.id"), nullable=False, index=True),
    Column("species", Text, nullable=False),
    Column("cultivar", Text, nullable=False),
    Column("trade_name", Text),
    Column("source", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("version", Integer, nullable=False, server_default=text("1")),
    CheckConstraint("status IN ('DRAFT', 'ACTIVE', 'ARCHIVED')", name="ck_plant_status"),
    CheckConstraint("version > 0", name="ck_plant_version"),
)
Index("uq_plant_species_cultivar", func.lower(plants.c.species), func.lower(plants.c.cultivar), unique=True)
characteristics = Table(
    "plant_characteristics", metadata,
    Column("plant_id", ForeignKey("plants.id"), primary_key=True),
    Column("source", Text, nullable=False),
    Column("observed_at", DateTime(timezone=True), nullable=False),
    Column("height_min", Numeric(8, 3)),
    Column("height_max", Numeric(8, 3)),
    Column("width_min", Numeric(8, 3)),
    Column("width_max", Numeric(8, 3)),
    Column("winter_low", Numeric(6, 2)),
    Column("winter_high", Numeric(6, 2)),
    Column("bloom_days_low", Integer),
    Column("bloom_days_high", Integer),
    Column("effect_years_low", Numeric(8, 3)),
    Column("effect_years_high", Numeric(8, 3)),
    Column("site_constraints", JSONB, nullable=False),
    *(
        CheckConstraint(
            f"({lo} IS NULL AND {hi} IS NULL) OR "
            f"({lo} IS NOT NULL AND {hi} IS NOT NULL AND {lo} >= {minimum} "
            f"AND {lo} <= {hi} AND {hi} <= {maximum})",
            name=f"ck_characteristic_{lo}",
        )
        for lo, hi, minimum, maximum in (
            ("height_min", "height_max", 0.001, 99999),
            ("width_min", "width_max", 0.001, 99999),
            ("winter_low", "winter_high", -80, 20),
            ("bloom_days_low", "bloom_days_high", 0, 366),
            ("effect_years_low", "effect_years_high", 0, 99999),
        )
    ),
)
offers = Table(
    "plant_offers", metadata,
    Column("id", Uuid, primary_key=True),
    Column("plant_id", ForeignKey("plants.id"), nullable=False, index=True),
    Column("sku", Text, nullable=False, unique=True),
    Column("class_code", Text, nullable=False),
    Column("container_l", Numeric(8, 3), nullable=False),
    Column("age_group", Text, nullable=False),
    Column("price", Numeric(12, 2), nullable=False),
    Column("available", Boolean, nullable=False),
    Column("observed_at", DateTime(timezone=True), nullable=False),
    Column("source", Text, nullable=False),
    CheckConstraint("container_l > 0 AND container_l <> 'NaN'::numeric", name="ck_offer_container"),
    CheckConstraint("price >= 0 AND price <> 'NaN'::numeric", name="ck_offer_price"),
)
images = Table(
    "plant_images", metadata,
    Column("id", Uuid, primary_key=True),
    Column("plant_id", ForeignKey("plants.id"), nullable=False),
    Column("url", Text, nullable=False),
    Column("alt", Text, nullable=False),
    Column("position", Integer, nullable=False),
    CheckConstraint("position >= 0", name="ck_plant_image_position"),
    UniqueConstraint("plant_id", "position"),
)
