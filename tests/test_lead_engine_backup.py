"""The backup of the Lead Engine database, and the proof that it comes back.

This database keeps its history and is never rebuilt, so a backup that
cannot be restored is worth nothing. A backup is therefore two files: the
dump, and next to it a description with the number of rows of every table
- counted in the very same moment the dump shows, also while jobs are
writing. The check restores the dump into a database of its own, counts
again and compares.

pg_dump and pg_restore run inside the database container, so these tests
need Docker and the running container "lead-engine-db"; without them they
skip. Every row here is invented (domains ending in .invalid).
"""
import json
import os
import shutil
import stat
import subprocess

import pytest
import sqlalchemy as sa
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from lead_engine import backup, migrate, models, settings
from lead_engine.models import Company, Email, JobItem, Person
from tests.lead_engine_db import (  # noqa: F401
    START, db, empty_database, migrated_database)

ROWS = {"public.company": 3, "public.person": 1, "public.email": 2,
        "public.job_item": 4, "public.alembic_version": 1}


@pytest.fixture(scope="module", autouse=True)
def _the_database_container():
    running = shutil.which("docker") and subprocess.run(
        ["docker", "inspect", "--format", "{{.State.Running}}",
         backup.CONTAINER], capture_output=True, text=True)
    if not running or running.stdout.strip() != "true":
        pytest.skip(f"the container {backup.CONTAINER} is not running - "
                    f"start it with: {START}")


@pytest.fixture
def loaded(migrated_database):
    """The settings, with the test database as the database."""
    return settings.load(environ={
        **os.environ,
        "LEAD_ENGINE_DB_NAME": make_url(migrated_database).database})


def _invented(session):
    session.add_all([
        Company(firma_uid="f-000000000001", kennung="müller-it.invalid",
                domain="müller-it.invalid",
                legal_name="Müller & Söhne IT GmbH", postcode="30159",
                city="Hannover", location="SRID=4326;POINT(9.732 52.3759)"),
        Company(firma_uid="f-000000000002", kennung="beispiel.invalid",
                domain="beispiel.invalid",
                legal_name='Beispiel "Zwei" GmbH\nzweite Zeile; mit, Zeichen'),
        Company(firma_uid="f-000000000003", kennung="dritte.invalid"),
    ])
    session.flush()
    person = Person(firma_uid="f-000000000001", full_name="Hans Müller",
                    name_key="hans müller", role="Geschäftsführer",
                    role_group="geschaeftsfuehrer")
    session.add(person)
    session.flush()
    session.add_all([
        Email(address="hans.mueller@müller-it.invalid", kind="personal",
              origin="generated", person_id=person.id,
              firma_uid="f-000000000001"),
        Email(address="info@beispiel.invalid", kind="generic",
              origin="published", firma_uid="f-000000000002"),
        *[JobItem(job_kind="demo", job_key="a", item_key=str(number),
                  payload={"number": number, "text": "ä € 日本"})
          for number in range(4)]])
    session.commit()


def _described(dump):
    return json.loads(dump.with_suffix(".json").read_text(encoding="utf-8"))


def _what_is_in(url):
    """The rows of a database a restore has to bring back, as plain values."""
    engine = sa.create_engine(url, poolclass=NullPool)
    with engine.connect() as connection:
        return {
            "companies": connection.execute(select(
                Company.firma_uid, Company.kennung, Company.legal_name,
                func.ST_AsText(Company.location), Company.created_at,
            ).order_by(Company.firma_uid)).all(),
            "people": connection.execute(select(
                Person.firma_uid, Person.full_name, Person.role)).all(),
            "emails": connection.execute(select(
                Email.address, Email.kind, Email.status,
            ).order_by(Email.address)).all(),
            "steps": connection.execute(select(
                JobItem.item_key, JobItem.payload, JobItem.status,
            ).order_by(JobItem.id)).all(),
            "step": connection.scalar(text(
                "SELECT version_num FROM alembic_version")),
        }


def _scratch_databases(loaded):
    engine = sa.create_engine(
        settings.database_url(loaded, database="postgres"),
        poolclass=NullPool)
    with engine.connect() as connection:
        return list(connection.scalars(text(
            "SELECT datname FROM pg_database WHERE datname LIKE :name"),
            {"name": backup.SCRATCH_PREFIX + "%"}))


# ------------------------------------------------------------ the backup

def test_a_backup_is_a_dump_and_its_description(db, loaded, tmp_path):
    _invented(db)

    dump = backup.create(tmp_path, loaded=loaded)

    assert sorted(path.name for path in tmp_path.iterdir()) == [
        dump.name, dump.with_suffix(".json").name]      # no half files
    assert dump.name.startswith(loaded.db_name + "-")
    assert dump.suffix == ".dump" and dump.stat().st_size > 0
    described = _described(dump)
    assert described["database"] == loaded.db_name
    assert described["schema_step"] == migrate.head()
    assert described["bytes"] == dump.stat().st_size
    # Later these files hold people: only the owner may read them.
    for path in tmp_path.iterdir():
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_the_description_counts_every_table_of_ours(db, loaded, tmp_path):
    _invented(db)

    tables = _described(backup.create(tmp_path, loaded=loaded))["tables"]

    ours = {f"public.{name}" for name in models.Base.metadata.tables}
    assert ours | {"public.alembic_version"} <= set(tables)
    assert "public.spatial_ref_sys" not in tables       # belongs to PostGIS
    assert {name: rows for name, rows in tables.items() if rows} == ROWS


def test_a_backup_is_never_written_over(db, loaded, tmp_path):
    first = backup.create(tmp_path, loaded=loaded, stamp="20261215-120000")

    with pytest.raises(backup.BackupError, match="already there"):
        backup.create(tmp_path, loaded=loaded, stamp="20261215-120000")

    assert first.exists()


def test_a_failed_dump_leaves_nothing_behind(loaded, tmp_path):
    def failing(command, **options):
        return subprocess.CompletedProcess(
            command, returncode=1, stderr=b"pg_dump: error: no such thing")

    with pytest.raises(backup.BackupError, match="no such thing"):
        backup.create(tmp_path, loaded=loaded, run=failing)

    assert list(tmp_path.iterdir()) == []


# ----------------------------------------------------------- the restore

def test_a_backup_comes_back_row_for_row(db, loaded, tmp_path,
                                         migrated_database, empty_database):
    _invented(db)
    before = _what_is_in(migrated_database)

    dump = backup.create(tmp_path, loaded=loaded)
    backup.restore(dump, make_url(empty_database).database, loaded=loaded)

    after = _what_is_in(empty_database)
    assert after == before
    assert after["companies"][0][1:4] == (
        "müller-it.invalid", "Müller & Söhne IT GmbH",
        "POINT(9.732 52.3759)")
    assert after["steps"][3][1] == {"number": 3, "text": "ä € 日本"}
    assert migrate.difference_to_models(empty_database) == []


def test_restore_refuses_a_database_that_is_not_empty(db, loaded, tmp_path):
    _invented(db)
    dump = backup.create(tmp_path, loaded=loaded)

    with pytest.raises(backup.BackupError, match="not empty"):
        backup.restore(dump, loaded.db_name, loaded=loaded)

    assert db.scalar(select(func.count()).select_from(Company)) == 3


# ------------------------------------------------------------- the check

def test_the_check_restores_counts_and_cleans_up(db, loaded, tmp_path):
    _invented(db)
    dump = backup.create(tmp_path, loaded=loaded)

    checked = backup.verify(dump, loaded=loaded)

    assert checked["rows"] == sum(ROWS.values())
    assert checked["tables"] == len(_described(dump)["tables"])
    assert _scratch_databases(loaded) == []


def test_rows_written_during_the_dump_do_not_spoil_the_numbers(
        db, loaded, tmp_path, migrated_database):
    _invented(db)

    def somebody_writes_first(command, **options):
        # After the rows were counted, before pg_dump reads the database.
        other = sa.create_engine(migrated_database, poolclass=NullPool)
        with other.begin() as connection:
            connection.execute(sa.insert(Company).values(
                firma_uid="f-000000000004", kennung="vierte.invalid"))
        return subprocess.run(command, **options)

    dump = backup.create(tmp_path, loaded=loaded, run=somebody_writes_first)

    assert db.scalar(select(func.count()).select_from(Company)) == 4
    assert _described(dump)["tables"]["public.company"] == 3
    assert backup.verify(dump, loaded=loaded)["rows"] == sum(ROWS.values())


def test_a_damaged_dump_is_noticed(db, loaded, tmp_path):
    _invented(db)
    dump = backup.create(tmp_path, loaded=loaded)
    whole = dump.read_bytes()
    dump.chmod(0o600)
    dump.write_bytes(whole[:len(whole) // 2])

    with pytest.raises(backup.BackupError, match="not the file"):
        backup.verify(dump, loaded=loaded)


def test_a_dump_without_its_description_is_not_trusted(db, loaded, tmp_path):
    dump = backup.create(tmp_path, loaded=loaded)
    dump.with_suffix(".json").unlink()

    with pytest.raises(backup.BackupError, match="description"):
        backup.verify(dump, loaded=loaded)


def test_missing_rows_are_noticed_and_named(db, loaded, tmp_path):
    _invented(db)
    dump = backup.create(tmp_path, loaded=loaded)
    described = _described(dump)
    described["tables"]["public.company"] = 5       # as if two were lost
    dump.with_suffix(".json").write_text(json.dumps(described),
                                         encoding="utf-8")

    with pytest.raises(backup.BackupError,
                       match="public.company: 3 restored, 5 written down"):
        backup.verify(dump, loaded=loaded)

    assert _scratch_databases(loaded) == []     # also after a failed check


# ------------------------------------------------------ the command line

def test_the_tool_makes_a_backup_and_checks_it(db, loaded, tmp_path,
                                               monkeypatch, capsys):
    _invented(db)
    monkeypatch.setenv("LEAD_ENGINE_DB_NAME", loaded.db_name)

    assert backup.main(["--folder", str(tmp_path)]) == 0

    said = capsys.readouterr().out
    dumps = list(tmp_path.glob("*.dump"))
    assert len(dumps) == 1 and str(dumps[0]) in said
    assert f"{sum(ROWS.values())} rows" in said
    assert "restored and counted: all equal" in said


def test_the_tool_checks_an_older_backup(db, loaded, tmp_path, monkeypatch,
                                         capsys):
    _invented(db)
    dump = backup.create(tmp_path, loaded=loaded)
    monkeypatch.setenv("LEAD_ENGINE_DB_NAME", loaded.db_name)

    assert backup.main(["--check", str(dump)]) == 0
    assert "restored and counted: all equal" in capsys.readouterr().out

    dump.with_suffix(".json").unlink()
    assert backup.main(["--check", str(dump)]) == 1
    assert "description" in capsys.readouterr().err
