import os

from alembic import context
from sqlalchemy import create_engine

from plantselect.infrastructure.database import metadata
from plantselect.modules.catalog import schema as catalog_schema
from plantselect.modules.assessment import schema as assessment_schema
from plantselect.modules.garden import schema as garden_schema
from plantselect.modules.decision import schema as decision_schema


url = context.config.attributes.get("database_url") or os.environ["PLANTSELECT_DATABASE_URL"]
if context.is_offline_mode():
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, target_metadata=metadata)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
