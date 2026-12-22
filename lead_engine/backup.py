"""A copy of the whole Lead Engine database, and the proof that it comes back.

    .venv/bin/python werkzeuge/lead-engine-backup.py
                                    make a backup and check it
    .venv/bin/python werkzeuge/lead-engine-backup.py --no-check
                                    only make it
    .venv/bin/python werkzeuge/lead-engine-backup.py --check FILE.dump
                                    check an older one

A backup is two files in laeufe/lead-engine/backups/ (not in git):

    lead_engine-<date>-<time>.dump   the database, in pg_dump's own format
    lead_engine-<date>-<time>.json   what is in it: the rows of every
                                     table, the schema step, and the size
                                     and checksum of the dump

How it works:

- pg_dump and pg_restore run inside the database container (docker exec).
  They are exactly the version of the server, nothing is installed on this
  machine, and no password travels on a command line.
- The rows are counted in the very moment the dump shows. One transaction
  fixes that moment, counts, and pg_dump reads the database as of that
  moment. So the numbers belong to the dump, also while jobs are writing.
- The check restores the dump into a new database of its own on the same
  server, counts again, compares with the description, and drops that
  database. The real database is only read.
- restore() fills a database that is empty and no other: it cannot write
  over anything.

A backup on the disk of the database protects against a mistake, not
against losing the disk. The two files have to be copied somewhere else;
where to is decided together with the server.

The schedule (phase 9, docs/lead-engine-faza9-plan-2026-12-22.md, V5)
keeps its backups apart, in backups/schedule/:

- one backup a day, restored as a proof; a third file,
  <name>.checked.json, says when and what came back;
- the runs of that day lean on it, not each on one of its own: a run
  started with LEAD_ENGINE_BACKUP_OF_THE_DAY naming such a backup takes it
  (reusable()), if it lies in that folder, is whole and was proven less than
  24 hours ago - else it makes its own, as always;
- of these backups the 7 newest proven ones stay, and the first proven one
  of each of the last 3 months. The schedule removes only its own, and only
  one with at least 7 newer proven ones (to_remove()). A backup made by hand
  lies in backups/ itself and is never removed by anything.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

from sqlalchemy import create_engine, exc, text
from sqlalchemy.pool import NullPool

from lead_engine import settings

PROJECT = Path(__file__).resolve().parent.parent
FOLDER = PROJECT / "laeufe" / "lead-engine" / "backups"
CONTAINER = "lead-engine-db"
SCRATCH_PREFIX = "lead_engine_restore_"

# The schedule's own backups (phase 9, V5).
SCHEDULE_FOLDER = FOLDER / "schedule"
CHECKED = ".checked.json"
DAY_BACKUP_ENV = "LEAD_ENGINE_BACKUP_OF_THE_DAY"
REUSE_HOURS = 24
KEEP_DAILY = 7
KEEP_MONTHS = 3

# Every table that is ours, in every schema: not the catalog of Postgres,
# and not what an extension brought along (PostGIS: spatial_ref_sys).
OUR_TABLES = text(r"""
    SELECT n.nspname, c.relname
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE c.relkind = 'r'
      AND n.nspname <> 'information_schema'
      AND n.nspname NOT LIKE 'pg\_%'
      AND NOT EXISTS (
          SELECT 1 FROM pg_depend d
          WHERE d.classid = 'pg_class'::regclass
            AND d.objid = c.oid AND d.deptype = 'e')
    ORDER BY 1, 2""")


class BackupError(RuntimeError):
    """The backup could not be made, or is not what it says it is."""


def _engine(loaded, database=None, **more):
    return create_engine(settings.database_url(loaded, database=database),
                         poolclass=NullPool, **more)


def table_rows(connection) -> dict:
    """The number of rows of every table of ours, as "schema.table"."""
    quote = connection.dialect.identifier_preparer.quote
    return {
        f"{schema}.{table}": connection.exec_driver_sql(
            f"SELECT count(*) FROM {quote(schema)}.{quote(table)}").scalar()
        for schema, table in connection.execute(OUR_TABLES).all()}


def _schema_step(connection):
    if connection.scalar(text(
            "SELECT to_regclass('public.alembic_version')")) is None:
        return None
    return connection.scalar(text("SELECT version_num FROM alembic_version"))


def _checksum(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _in_the_container(run, docker, arguments, **streams):
    try:
        done = run([docker, "exec", *arguments], stderr=subprocess.PIPE,
                   **streams)
    except FileNotFoundError:
        raise BackupError(f"{docker!r} was not found: the backup needs "
                          "Docker and the running database container"
                          ) from None
    if done.returncode != 0:
        said = (done.stderr or b"").decode("utf-8", "replace").strip()
        raise BackupError(said
                          or f"the command ended with {done.returncode}")


def create(folder=FOLDER, *, loaded=None, run=subprocess.run, stamp=None,
           docker="docker") -> Path:
    """Write a backup into the folder; returns the path of the dump.

    Only the owner may read the two files: later they hold people.
    """
    loaded = settings.load() if loaded is None else loaded
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = stamp or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    dump = folder / f"{loaded.db_name}-{stamp}.dump"
    description = dump.with_suffix(".json")
    part = dump.with_suffix(".dump.part")
    if dump.exists() or description.exists():
        raise BackupError(f"{dump.name} is already there; a backup is never "
                          "written over")

    engine = _engine(loaded)
    try:
        with engine.connect().execution_options(
                isolation_level="REPEATABLE READ",
                postgresql_readonly=True) as connection, connection.begin():
            # From here on this transaction sees one fixed moment, and so
            # does pg_dump, which is handed the same moment.
            moment = connection.scalar(text("SELECT pg_export_snapshot()"))
            described = {
                "database": loaded.db_name,
                "created_at": datetime.now(timezone.utc).isoformat(
                    timespec="seconds"),
                "postgres": connection.scalar(text("SHOW server_version")),
                "schema_step": _schema_step(connection),
                "dump": dump.name,
                "tables": table_rows(connection),
            }
            with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT
                                   | os.O_EXCL, 0o600), "wb") as target:
                _in_the_container(run, docker, [
                    CONTAINER, "pg_dump", "--username", loaded.db_user,
                    "--dbname", loaded.db_name, "--format=custom",
                    "--snapshot", moment], stdout=target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    finally:
        engine.dispose()

    os.replace(part, dump)
    described["bytes"] = dump.stat().st_size
    described["sha256"] = _checksum(dump)
    with os.fdopen(os.open(description, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                           0o600), "w", encoding="utf-8") as target:
        json.dump(described, target, indent=2, ensure_ascii=False)
        target.write("\n")
    return dump


def restore(dump, database, *, loaded=None, run=subprocess.run,
            docker="docker"):
    """Fill an EMPTY database from a dump.

    A database that holds a table of ours is refused: a restore never
    writes over anything. The database has to exist.
    """
    loaded = settings.load() if loaded is None else loaded
    engine = _engine(loaded, database)
    try:
        with engine.connect() as connection:
            if connection.execute(OUR_TABLES).first() is not None:
                raise BackupError(
                    f"the database {database!r} is not empty; a dump is "
                    "only restored into an empty database")
    finally:
        engine.dispose()
    with open(dump, "rb") as source:
        # One transaction: the dump arrives whole or not at all.
        _in_the_container(run, docker, [
            "-i", CONTAINER, "pg_restore", "--username", loaded.db_user,
            "--dbname", database, "--no-owner", "--single-transaction"],
            stdin=source, stdout=subprocess.PIPE)


def verify(dump, *, loaded=None, run=subprocess.run, docker="docker") -> dict:
    """Prove that a backup comes back: restore it into a database of its
    own, count, compare with its description, and drop that database."""
    loaded = settings.load() if loaded is None else loaded
    dump = Path(dump)
    description = dump.with_suffix(".json")
    if not description.exists():
        raise BackupError(f"no description ({description.name}) next to the "
                          "dump: its numbers cannot be checked")
    described = json.loads(description.read_text(encoding="utf-8"))
    if (not dump.exists() or dump.stat().st_size != described["bytes"]
            or _checksum(dump) != described["sha256"]):
        raise BackupError(f"{dump.name} is not the file that was written: "
                          "size or checksum differ from its description")

    scratch = SCRATCH_PREFIX + secrets.token_hex(6)
    admin = _engine(loaded, "postgres", isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{scratch}"'))
        try:
            restore(dump, scratch, loaded=loaded, run=run, docker=docker)
            engine = _engine(loaded, scratch)
            try:
                with engine.connect() as connection:
                    restored = table_rows(connection)
            finally:
                engine.dispose()
        finally:
            with admin.connect() as connection:
                connection.execute(text(
                    f'DROP DATABASE IF EXISTS "{scratch}" WITH (FORCE)'))
    finally:
        admin.dispose()

    written = described["tables"]
    differences = [
        f"{name}: {restored.get(name, 'nothing')} restored, "
        f"{written.get(name, 'nothing')} written down"
        for name in sorted(set(written) | set(restored))
        if restored.get(name) != written.get(name)]
    if differences:
        raise BackupError("the restored database is not what was written "
                          "down - " + "; ".join(differences))
    return {"tables": len(restored), "rows": sum(restored.values()),
            "schema_step": described.get("schema_step")}


# ------------------------------------------------ the schedule's backups

def _write_once(path, data) -> None:
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                           0o600), "w", encoding="utf-8") as target:
        json.dump(data, target, indent=2, ensure_ascii=False, default=str)
        target.write("\n")


def checked_path(dump) -> Path:
    dump = Path(dump)
    return dump.with_name(dump.stem + CHECKED)


def note_checked(dump, checked: dict, now=None) -> Path:
    """Write down that a backup came back (phase 9, V5): when, and what was
    counted. Never written over."""
    now = now or datetime.now(timezone.utc)
    path = checked_path(dump)
    _write_once(path, {"dump": Path(dump).name,
                       "checked_at": now.isoformat(timespec="seconds"),
                       **checked})
    return path


def _json_of(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def reusable(dump, now=None, folder=None, hours=REUSE_HOURS):
    """The backup a run of the schedule may lean on instead of making its
    own (V5), or None: it lies in the schedule's folder, its dump is whole -
    the size its description says - and it was restored as a proof less
    than `hours` ago."""
    now = now or datetime.now(timezone.utc)
    folder = Path(folder or SCHEDULE_FOLDER)
    dump = Path(dump)
    try:
        if dump.resolve().parent != folder.resolve():
            return None
        size = dump.stat().st_size
    except OSError:
        return None
    described = _json_of(dump.with_suffix(".json"))
    checked = _json_of(checked_path(dump))
    if not described or not checked or described.get("bytes") != size:
        return None
    try:
        checked_at = datetime.fromisoformat(checked["checked_at"])
    except (KeyError, TypeError, ValueError):
        return None
    if not timedelta(0) <= now - checked_at <= timedelta(hours=hours):
        return None
    return {"dump": str(dump), "reused": True,
            "checked_at": checked["checked_at"],
            "tables": checked.get("tables"), "rows": checked.get("rows"),
            "schema_step": described.get("schema_step")}


def schedule_backups(folder=None) -> list[dict]:
    """The schedule's backups, newest first: when each was made, its size,
    and whether it was proven."""
    folder = Path(folder or SCHEDULE_FOLDER)
    found = []
    for dump in sorted(folder.glob("*.dump")) if folder.exists() else []:
        described = _json_of(dump.with_suffix(".json")) or {}
        checked = _json_of(checked_path(dump))
        try:
            made = datetime.fromisoformat(described["created_at"])
        except (KeyError, TypeError, ValueError):
            made = datetime.fromtimestamp(dump.stat().st_mtime, timezone.utc)
        found.append({"dump": dump, "created_at": made,
                      "bytes": dump.stat().st_size,
                      "checked": bool(checked),
                      "checked_at": (checked or {}).get("checked_at")})
    return sorted(found, key=lambda entry: entry["created_at"], reverse=True)


def to_remove(backups, keep_daily=KEEP_DAILY, keep_months=KEEP_MONTHS):
    """Which of the schedule's backups may go (V5): every one with at least
    keep_daily newer proven ones, except the first proven one of each of
    the last keep_months months."""
    proven = [entry for entry in backups if entry["checked"]]
    if len(proven) <= keep_daily:
        return []
    kept_months = {}
    for entry in sorted(proven, key=lambda entry: entry["created_at"]):
        kept_months.setdefault(entry["created_at"].strftime("%Y-%m"),
                               entry["dump"])
    newest_months = sorted(kept_months)[-keep_months:]
    keep = {kept_months[month] for month in newest_months}
    limit = proven[keep_daily - 1]["created_at"]
    return [entry["dump"] for entry in backups
            if entry["created_at"] < limit and entry["dump"] not in keep]


def remove(dumps, folder=None) -> list[str]:
    """Take the schedule's backups away, with their two notes. Refuses
    anything outside the schedule's folder."""
    folder = Path(folder or SCHEDULE_FOLDER).resolve()
    removed = []
    for dump in dumps:
        dump = Path(dump)
        if dump.resolve().parent != folder:
            raise BackupError(f"{dump} is not one of the schedule's backups; "
                              "it is not removed")
        for path in (dump, dump.with_suffix(".json"), checked_path(dump)):
            path.unlink(missing_ok=True)
        removed.append(dump.name)
    return removed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Back up the Lead Engine database and check the backup.")
    parser.add_argument("--folder", type=Path, default=FOLDER,
                        help=f"where the backup goes (default: {FOLDER})")
    parser.add_argument("--no-check", action="store_true",
                        help="do not restore the new backup as a check")
    parser.add_argument("--check", type=Path, metavar="FILE.dump",
                        help="check this older backup, make no new one")
    asked = parser.parse_args(argv)
    try:
        dump = asked.check
        if dump is None:
            dump = create(asked.folder)
            described = json.loads(
                dump.with_suffix(".json").read_text(encoding="utf-8"))
            print(f"backup written: {dump}")
            print(f"  {described['bytes']:,} bytes, "
                  f"{len(described['tables'])} tables, "
                  f"{sum(described['tables'].values())} rows, schema step "
                  f"{described['schema_step']}")
        if not asked.no_check:
            checked = verify(dump)
            print("restored and counted: all equal "
                  f"({checked['tables']} tables, {checked['rows']} rows)")
    except (BackupError, settings.SettingsError) as error:
        print(f"failed: {error}", file=sys.stderr)
        return 1
    except exc.OperationalError as error:
        reason = str(error.orig).strip().splitlines()[0]
        print(f"failed: the database is not reachable ({reason})",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
