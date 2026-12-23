"""The real Lead Engine database is out of reach for every test (23.12.2026).

Why: on 23.12.2026 the full suite made 22 backups of the real database
(lead_engine) into laeufe/lead-engine/backups/. Some tests ran a command
without replacing its backup, and the backup took the database that .env
names. The database was only read, but the files lay among the real backups,
and with the database at several GB each such backup takes minutes and
gigabytes.

Two layers, like the old chain's guard (tests/old_postgres_guard.py):

1. close_real_lead_engine(environ), called by tests/conftest.py before
   anything else is imported: a test that names no database reaches one
   that does not exist, NO_DATABASE. Programs a test starts inherit it.
   A test that needs a database names its own (tests/lead_engine_db.py:
   lead_engine_test_<random>), as the worker tests and the API tests do.
2. guard_backups(monkeypatch), from an autouse fixture: a backup in a test
   is of a test database and goes into a folder of the test. Anything else
   fails the test by name - pytest.fail is no Exception, so no command
   swallows it as an ordinary error.

The fix for a test that fails here is the 'backups' fixture of
tests/test_lead_engine_impressum_command.py, or a database of its own.
"""
import inspect
from pathlib import Path

import pytest

TEST_PREFIX = "lead_engine_test_"        # tests/lead_engine_db.py names them so
NO_DATABASE = "lead_engine_guard_no_database"
REAL_BACKUPS = (Path(__file__).resolve().parent.parent
                / "laeufe" / "lead-engine" / "backups")


def close_real_lead_engine(environ) -> None:
    """The database a test reaches without naming one: none. A test
    database named from outside (lead_engine_test_...) stays."""
    if not environ.get("LEAD_ENGINE_DB_NAME", "").startswith(TEST_PREFIX):
        environ["LEAD_ENGINE_DB_NAME"] = NO_DATABASE


def inside(folder, root) -> bool:
    """Whether the folder is root or lies somewhere under it."""
    folder, root = Path(folder).resolve(), Path(root).resolve()
    return folder == root or root in folder.parents


def guard_backups(monkeypatch) -> None:
    """lead_engine.backup.create only for a test database and a test folder."""
    try:
        from lead_engine import backup, settings
    except ImportError:                   # a machine without the Lead Engine
        return
    real = backup.create
    default_folder = inspect.signature(real).parameters["folder"].default

    def guarded_create(folder=None, *, loaded=None, **rest):
        target = default_folder if folder is None else folder
        name = (settings.load() if loaded is None else loaded).db_name
        if not name.startswith(TEST_PREFIX):
            pytest.fail(f"a test started a backup of {name!r}, not a test "
                        f"database: give the test the 'backups' fixture or a "
                        f"database of its own (tests/lead_engine_guard.py)",
                        pytrace=False)
        if inside(target, REAL_BACKUPS):
            pytest.fail(f"a test wrote a backup into {REAL_BACKUPS}: a test "
                        f"writes into a folder of its own "
                        f"(tests/lead_engine_guard.py)", pytrace=False)
        return real(target, loaded=loaded, **rest)

    monkeypatch.setattr(backup, "create", guarded_create)
