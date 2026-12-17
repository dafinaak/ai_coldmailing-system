"""Test databases for the Lead Engine.

Tests never write into the real database "lead_engine". A test gets a
database of its own on the same server, named lead_engine_test_<random>,
and that database is dropped afterwards.

When the server is not running, the tests that need it skip - the rest of
the suite runs without Docker, as it always did.

Use, in a test module:

    from tests.lead_engine_db import (  # noqa: F401
        db, empty_database, migrated_database)
"""
import secrets

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from lead_engine import migrate, models, settings

TEST_PREFIX = "lead_engine_test_"
START = "werkzeuge/lead-engine-stack.sh up db"


def _loaded():
    try:
        return settings.load()
    except settings.SettingsError as error:
        pytest.skip(f"Lead Engine database: {error}")


def _admin(loaded):
    """An engine that may create and drop databases; skips without server."""
    engine = sa.create_engine(
        settings.database_url(loaded, database="postgres"),
        isolation_level="AUTOCOMMIT", poolclass=NullPool,
        connect_args={"connect_timeout": 3})
    try:
        with engine.connect() as connection:
            connection.execute(sa.text("SELECT 1"))
    except sa.exc.OperationalError as error:
        reason = str(error.orig).strip().splitlines()[0]
        pytest.skip("Lead Engine database not reachable - start it with: "
                    f"{START} ({reason})")
    return engine


def _create(admin) -> str:
    name = TEST_PREFIX + secrets.token_hex(6)
    with admin.connect() as connection:
        connection.execute(sa.text(f'CREATE DATABASE "{name}"'))
    return name


def _drop(admin, name):
    assert name.startswith(TEST_PREFIX), name
    with admin.connect() as connection:
        connection.execute(sa.text(
            f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


def _fresh():
    loaded = _loaded()
    admin = _admin(loaded)
    name = _create(admin)
    return admin, name, settings.database_url(loaded, database=name)


@pytest.fixture
def empty_database():
    """The URL of a new, empty database."""
    admin, name, url = _fresh()
    try:
        yield url
    finally:
        _drop(admin, name)


@pytest.fixture(scope="module")
def migrated_database():
    """The URL of a new database with the schema at its newest step."""
    admin, name, url = _fresh()
    try:
        migrate.upgrade(url)
        yield url
    finally:
        _drop(admin, name)


def empty_the_tables(url):
    """Every table of the schema empty again, counters back at 1."""
    names = ", ".join(f'"{table.name}"'
                      for table in models.Base.metadata.sorted_tables)
    engine = sa.create_engine(url, poolclass=NullPool)
    with engine.begin() as connection:
        connection.execute(sa.text(
            f"TRUNCATE TABLE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db(migrated_database):
    """A session on the migrated test database, with empty tables."""
    empty_the_tables(migrated_database)
    engine = sa.create_engine(migrated_database, poolclass=NullPool)
    with Session(engine) as session:
        yield session
