"""The schema of the Lead Engine database, changed in numbered steps.

The database keeps its history, so it is never rebuilt. Every change of
the schema is one file in lead_engine/migrations/versions/ (a "step"), and
the database remembers which step it is at.

    python -m lead_engine.migrate upgrade     bring the schema to the newest step
    python -m lead_engine.migrate current     the step the database is at
    python -m lead_engine.migrate head        the newest step there is
    python -m lead_engine.migrate check       do tables and steps still agree?
    python -m lead_engine.migrate new "what changes"
                                              write the next step from the
                                              difference to models.py; read
                                              the file before using it

There is no command for going back. Taking a step back drops tables and
columns, and with them data; downgrade() exists for the tests and refuses
every database that is not a test database.

The stack runs "upgrade" once before the API and the worker start
(service "migrate" in deploy/docker-compose.lead-engine.yml).
"""
from pathlib import Path
import sys

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from lead_engine import models, settings

STEPS = Path(__file__).resolve().parent / "migrations"
TEST_PREFIX = "lead_engine_test_"
# Tables PostGIS brings along; they are not ours to compare or to change.
NOT_OURS = {"spatial_ref_sys"}


class Refused(RuntimeError):
    """The step would delete data in a database that is not a test one."""


def _url(url):
    if url is None:
        return settings.database_url(settings.load())
    return make_url(url)


def _config(url=None) -> Config:
    config = Config()
    config.set_main_option("script_location", str(STEPS).replace("%", "%%"))
    if url is not None:
        # As an object, not as text: a password may hold any character.
        config.attributes["url"] = url
    return config


def include_object(object_, name, type_, reflected, compare_to):
    """What the comparison between database and models looks at."""
    return not (type_ == "table" and name in NOT_OURS)


def upgrade(url=None, step="head"):
    command.upgrade(_config(_url(url)), step)


def downgrade(url=None, step="base"):
    target = _url(url)
    if not (target.database or "").startswith(TEST_PREFIX):
        raise Refused(
            "taking the schema down deletes data; it is only done in a test "
            f"database ({TEST_PREFIX}...), not in {target.database!r}")
    command.downgrade(_config(target), step)


def head() -> str:
    """The newest step there is."""
    return ScriptDirectory.from_config(_config()).get_current_head()


def _with_context(url, work):
    engine = create_engine(_url(url), poolclass=NullPool)
    try:
        with engine.connect() as connection:
            return work(MigrationContext.configure(connection, opts={
                "compare_type": True, "compare_server_default": True,
                "include_object": include_object}))
    finally:
        engine.dispose()


def current(url=None):
    """The step the database is at; None when it has no schema yet."""
    return _with_context(url, lambda context: context.get_current_revision())


def difference_to_models(url=None) -> list:
    """What a database at the newest step lacks or has too much, compared
    with lead_engine/models.py. Empty: they describe the same schema."""
    return _with_context(url, lambda context: compare_metadata(
        context, models.Base.metadata))


def new_step(message, url=None):
    """Write the next step from the difference between database and models."""
    return command.revision(_config(_url(url)), message=message,
                            autogenerate=True)


def main(argv=None) -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    action = words[0] if words else "current"
    if action == "upgrade":
        upgrade()
        print(f"schema is at step {current()}")
    elif action == "current":
        print(current())
    elif action == "head":
        print(head())
    elif action == "check":
        difference = difference_to_models()
        for line in difference:
            print(line)
        print("tables and steps agree" if not difference
              else f"{len(difference)} difference(s)")
        return 1 if difference else 0
    elif action == "new" and len(words) == 2:
        new_step(words[1])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
