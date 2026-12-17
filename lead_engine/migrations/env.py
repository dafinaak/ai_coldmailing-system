"""How a schema step reaches the database (run by Alembic, not imported).

The URL comes from lead_engine/migrate.py as an object. All waiting steps
run in ONE transaction: either the schema arrives at the new step or it
stays exactly where it was. A lock makes a second upgrade that starts at
the same moment wait for the first, and then find nothing left to do.
"""
from alembic import context
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from lead_engine import migrate, models

# Any fixed number: it only has to be the same for everyone who upgrades.
UPGRADE_LOCK = 4_711_202_612


def run():
    if context.is_offline_mode():
        raise RuntimeError("steps run against the database, not into a file")
    engine = create_engine(context.config.attributes["url"],
                           poolclass=NullPool)
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=models.Base.metadata,
                include_object=migrate.include_object,
                compare_type=True, compare_server_default=True)
            with context.begin_transaction():
                connection.execute(
                    text("SELECT pg_advisory_xact_lock(:lock)"),
                    {"lock": UPGRADE_LOCK})
                context.run_migrations()
    finally:
        engine.dispose()


run()
