"""Seed verified Hydrangea paniculata identities and the reference rubric."""

from uuid import NAMESPACE_URL, uuid5

import sqlalchemy as sa
from alembic import op


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

RHS_TRIAL = "https://www.rhs.org.uk/plants/trials-awards/plant-trial-results/hydrangea-paniculata"
CULTIVARS = (
    ("Big Ben", None), ("Big Chine Continental", None), ("Big Chine", None),
    ("Dolly", "White Caps"), ("Garnet", None), ("Jane", "Little Lime"),
    ("Le Vasterival", None), ("Levana", None), ("Limelight", None),
    ("Mathilde", None), ("Melody", None), ("Phantom", None), ("Pink Cloud", None),
    ("Polar Bear", None), ("Rosy Morn", None), ("Ruby", None), ("Savill Lace", None),
    ("Shikoku Flash", None), ("Silver Dollar", None), ("White Lady", None),
    ("White Tiara", None), ("Wim's Red", None), ("Bulk", "Early Sensation"),
    ("Piihpi", "Baby Lace"), ("Ilvobo", "Bobo"), ("Hpopr013", "Candlelight"),
    ("Vlasveld 02", "Confetti"), ("Rendia", "Diamant Rouge"), ("Hpopr018", "Early Harry"),
    ("Smhpfl", "Fire Light"), ("Rou201406", "Graffiti"), ("Renxolor", "Pastelgreen"),
    ("Dvppinky", "Pinky-Winky"), ("Frenne", "Skyfall"), ("Rensun", "Sundae Fraise"),
    ("Renhy", "Vanille Fraise"),
)
SIZES = (
    ("Ilvobo", "322090/hydrangea-paniculata-bobo-ilvobo", "0.5", "1", "1", "1.5"),
    ("Limelight", "154246/hydrangea-paniculata-limelight", "1.5", "2.5", "1.5", "2.5"),
    ("Phantom", "177820/hydrangea-paniculata-phantom", "1", "1.5", "1.5", "2.5"),
)
SCALE_TERMS = (
    ("VL", "VP", "{0,0,0.1,0.2}"),
    ("L", "P", "{0.1,0.2,0.2,0.3}"),
    ("ML", "MP", "{0.2,0.3,0.4,0.5}"),
    ("M", "F", "{0.4,0.5,0.5,0.6}"),
    ("MH", "MG", "{0.5,0.6,0.7,0.8}"),
    ("H", "G", "{0.7,0.8,0.8,0.9}"),
    ("VH", "VG", "{0.8,0.9,1,1}"),
)
RUBRIC = (
    ("C1", "Стоимость растения", "MIN", "EXACT", "RUB"),
    ("C2", "Зимостойкость", "MAX", "INTERVAL", "°C"),
    ("C3", "Декоративность", "MAX", "EXPERT", None),
    ("C4", "Продолжительность цветения", "MAX", "INTERVAL", "days"),
    ("C5", "Сложность ухода", "MIN", "EXPERT", None),
    ("C6", "Устойчивость к заболеваниям", "MAX", "EXPERT", None),
    ("C7", "Соответствие освещённости", "MAX", "MATCH", None),
    ("C8", "Соответствие почве", "MAX", "MATCH", None),
    ("C9", "Срок до декоративного эффекта", "MIN", "INTERVAL", "years"),
    ("C10", "Соответствие размеру", "MAX", "MATCH", None),
)


def _id(key):
    return str(uuid5(NAMESPACE_URL, f"urn:plantselect:catalog-v1:{key}"))


def _insert(name, rows):
    table = sa.table(name, *(sa.column(key) for key in rows[0]))
    for row in rows:
        values = {
            key: sa.null() if value is None else op.inline_literal(
                value, type_=sa.Integer() if isinstance(value, int) else sa.Text()
            )
            for key, value in row.items()
        }
        op.execute(table.insert().values(**values))


def _delete_ids(table, ids, column="id"):
    target = sa.table(table, sa.column(column))
    op.execute(target.delete().where(target.c[column].in_([op.inline_literal(value) for value in ids])))


def upgrade():
    category = _id("hydrangea-paniculata")
    _insert("plant_categories", [
        {"id": category, "code": "HYDRANGEA_PANICULATA", "name": "Гортензии метельчатые"},
    ])
    _insert("plants", [
        {"id": _id(cultivar), "category_id": category, "species": "Hydrangea paniculata", "cultivar": cultivar,
         "trade_name": name, "source": RHS_TRIAL, "status": "ACTIVE"}
        for cultivar, name in CULTIVARS
    ])
    _insert("plant_characteristics", [
        {"plant_id": _id(cultivar), "source": f"https://www.rhs.org.uk/plants/{path}/details",
         "observed_at": "2026-12-15T00:00:00Z", "height_min": low_h, "height_max": high_h,
         "width_min": low_w, "width_max": high_w, "site_constraints": "{}"}
        for cultivar, path, low_h, high_h, low_w, high_w in SIZES
    ])
    rating, weight = _id("RATING"), _id("WEIGHT")
    _insert("linguistic_scales", [
        {"id": identifier, "code": f"VIKOR_{purpose}", "version": 1, "purpose": purpose}
        for identifier, purpose in ((rating, "RATING"), (weight, "WEIGHT"))
    ])
    _insert("linguistic_terms", [
        {"scale_id": scale_id, "code": code, "ordinal": ordinal, "value": number}
        for ordinal, (weight_code, rating_code, number) in enumerate(SCALE_TERMS)
        for scale_id, code in ((weight, weight_code), (rating, rating_code))
    ])
    _insert("criteria", [
        {"id": _id(code), "code": code, "version": 1, "name": name, "direction": direction,
         "source_kind": kind, "unit": unit, "assessment_scale_id": rating if kind == "EXPERT" else None}
        for code, name, direction, kind, unit in RUBRIC
    ])


def downgrade():
    _delete_ids("criteria", [_id(row[0]) for row in RUBRIC])
    scale_ids = [_id("RATING"), _id("WEIGHT")]
    _delete_ids("linguistic_terms", scale_ids, "scale_id")
    _delete_ids("linguistic_scales", scale_ids)
    _delete_ids("plant_characteristics", [_id(row[0]) for row in SIZES], "plant_id")
    _delete_ids("plants", [_id(row[0]) for row in CULTIVARS])
    _delete_ids("plant_categories", [_id("hydrangea-paniculata")])
