from uuid import uuid4

from sqlalchemy import delete, func, insert, or_, select, update

from plantselect.modules.catalog.schema import categories, characteristics, images, offers, plants


class SqlCatalogRepository:
    def __init__(self, session):
        self.session = session

    def category(self, category_id, *, lock=False):
        query = select(categories).where(categories.c.id == category_id)
        return self.session.execute(query.with_for_update() if lock else query).mappings().one_or_none()

    def active_category_id(self, code):
        return self.session.scalar(select(categories.c.id).where(categories.c.code == code, categories.c.active))

    def categories(self, cursor, limit):
        query = select(categories).where(categories.c.active).order_by(categories.c.id).limit(limit)
        if cursor:
            query = query.where(categories.c.id > cursor)
        return self.session.execute(query).mappings().all()

    def plant(self, plant_id, *, lock=False):
        query = select(plants).where(plants.c.id == plant_id)
        return self.session.execute(query.with_for_update() if lock else query).mappings().one_or_none()

    def page(self, *, cursor, limit, category_id=None, available=None, internal=False, search=None):
        query = select(plants).join(categories).order_by(plants.c.id).limit(limit)
        if not internal:
            query = query.where(plants.c.status == "ACTIVE", categories.c.active)
        if cursor:
            query = query.where(plants.c.id > cursor)
        if category_id:
            query = query.where(plants.c.category_id == category_id)
        if search:
            term = search.strip().lower()
            query = query.where(or_(
                func.lower(plants.c.cultivar).contains(term, autoescape=True),
                func.lower(plants.c.trade_name).contains(term, autoescape=True),
            ))
        if available is not None:
            present = select(offers.c.id).where(offers.c.plant_id == plants.c.id, offers.c.available).exists()
            query = query.where(present if available else ~present)
        return self.session.execute(query).mappings().all()

    def card_offers(self, plant_ids):
        if not plant_ids:
            return {}
        ranked = select(
            offers,
            func.row_number().over(
                partition_by=offers.c.plant_id,
                order_by=(offers.c.available.desc(), offers.c.price, offers.c.id),
            ).label("position"),
        ).where(offers.c.plant_id.in_(plant_ids)).subquery()
        rows = self.session.execute(select(ranked).where(ranked.c.position == 1)).mappings()
        return {
            row["plant_id"]: {column.name: row[column.name] for column in offers.c if column.name != "plant_id"}
            for row in rows
        }

    def offer_classes(self, category_id):
        query = select(
            offers.c.class_code.label("code"),
            func.min(offers.c.container_l).label("container_l"),
            func.min(offers.c.age_group).label("age_group"),
        ).select_from(offers.join(plants).join(categories)).where(
            plants.c.category_id == category_id, plants.c.status == "ACTIVE", categories.c.active,
        ).group_by(offers.c.class_code).having(
            func.count(offers.c.container_l.distinct()) == 1,
            func.count(offers.c.age_group.distinct()) == 1,
        ).order_by(offers.c.class_code)
        return self.session.execute(query).mappings().all()

    def decision_candidates(self, category_id, offer_class):
        joined = plants.outerjoin(characteristics, plants.c.id == characteristics.c.plant_id)
        rows = self.session.execute(select(plants, characteristics).select_from(joined).where(
            plants.c.category_id == category_id, plants.c.status == "ACTIVE",
        ).order_by(plants.c.id)).mappings()
        candidates = {}
        for row in rows:
            candidate = {column.name: row[column] for column in plants.c}
            candidate["characteristics"] = (
                {column.name: row[column] for column in characteristics.c}
                if row[characteristics.c.plant_id] is not None else None
            )
            candidate["offers"] = []
            candidates[candidate["id"]] = candidate
        if candidates:
            matched_offers = self.session.execute(select(offers).where(
                offers.c.class_code == offer_class, offers.c.plant_id.in_(candidates),
            ).order_by(offers.c.id)).mappings()
            for row in matched_offers:
                candidates[row["plant_id"]]["offers"].append(dict(row))
        return list(candidates.values())

    def detail(self, plant):
        plant_id = plant["id"]
        result = dict(plant)
        result["characteristics"] = self.session.execute(select(characteristics).where(
            characteristics.c.plant_id == plant_id
        )).mappings().one_or_none()
        result["offers"] = self.session.execute(select(offers).where(
            offers.c.plant_id == plant_id
        ).order_by(offers.c.sku)).mappings().all()
        result["images"] = self.session.execute(select(images).where(
            images.c.plant_id == plant_id
        ).order_by(images.c.position)).mappings().all()
        return result

    def insert_category(self, values):
        return self.session.execute(insert(categories).values(**values).returning(categories)).mappings().one()

    def update_category(self, category_id, values):
        return self.session.execute(update(categories).where(
            categories.c.id == category_id
        ).values(**values).returning(categories)).mappings().one()

    def insert_plant(self, values):
        return self.session.execute(insert(plants).values(**values).returning(plants)).mappings().one()

    def update_plant(self, plant_id, values):
        return self.session.execute(update(plants).where(
            plants.c.id == plant_id
        ).values(**values).returning(plants)).mappings().one()

    def replace_characteristics(self, plant_id, data):
        self.session.execute(delete(characteristics).where(characteristics.c.plant_id == plant_id))
        if data is not None:
            values = {"site_constraints": {}, **data}
            self.session.execute(insert(characteristics).values(plant_id=plant_id, **values))

    def replace_offers(self, plant_id, data):
        current = {row.sku: row.id for row in self.session.execute(
            select(offers.c.sku, offers.c.id).where(offers.c.plant_id == plant_id)
        )}
        kept = {item["sku"] for item in data}
        if current.keys() - kept:
            self.session.execute(delete(offers).where(
                offers.c.plant_id == plant_id, offers.c.sku.in_(current.keys() - kept)
            ))
        for item in data:
            if item["sku"] in current:
                self.session.execute(update(offers).where(
                    offers.c.id == current[item["sku"]]
                ).values(**item))
            else:
                self.session.execute(insert(offers).values(id=uuid4(), plant_id=plant_id, **item))

    def replace_images(self, plant_id, data):
        self.session.execute(delete(images).where(images.c.plant_id == plant_id))
        if data:
            self.session.execute(insert(images), [
                dict(item, id=uuid4(), plant_id=plant_id, position=index) for index, item in enumerate(data)
            ])
