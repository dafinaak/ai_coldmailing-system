"""The real Lead Engine database stays out of reach of the tests
(tests/lead_engine_guard.py, 23.12.2026).

Every backup here names a host that is never asked, so not even a test that
fails can reach a real database: the guard has to stop it before that."""
import os
from dataclasses import replace

import pytest

from lead_engine import backup, settings
from tests import lead_engine_guard as guard

NOWHERE = "host-that-is-never-asked.invalid"


def _loaded(name):
    return replace(settings.load(), db_name=name, db_host=NOWHERE)


def _never(*args, **kwargs):
    raise AssertionError("pg_dump must not be started")


def test_a_test_that_names_no_database_reaches_none():
    assert settings.load().db_name == guard.NO_DATABASE
    assert not guard.NO_DATABASE.startswith(guard.TEST_PREFIX)


def test_a_program_that_a_test_starts_inherits_that():
    assert os.environ["LEAD_ENGINE_DB_NAME"] == guard.NO_DATABASE


def test_a_backup_of_the_real_database_fails_the_test(tmp_path):
    with pytest.raises(pytest.fail.Exception, match="not a test database"):
        backup.create(tmp_path, loaded=_loaded("lead_engine"), run=_never)


def test_a_backup_into_the_real_folder_fails_the_test():
    with pytest.raises(pytest.fail.Exception, match="laeufe/lead-engine/backups"):
        backup.create(loaded=_loaded(guard.TEST_PREFIX + "x"), run=_never)


def test_the_real_folder_holds_its_subfolders_but_not_a_test_folder(tmp_path):
    assert guard.inside(guard.REAL_BACKUPS, guard.REAL_BACKUPS)
    assert guard.inside(guard.REAL_BACKUPS / "schedule", guard.REAL_BACKUPS)
    assert not guard.inside(tmp_path, guard.REAL_BACKUPS)
    assert not guard.inside(guard.REAL_BACKUPS.parent, guard.REAL_BACKUPS)


def test_a_backup_of_a_test_database_into_a_test_folder_goes_on(tmp_path):
    # The guard lets it through, and the real backup then fails on the host
    # that is never asked: an ordinary error. Had the guard stopped it, its
    # pytest.fail would not be caught here and this test would fail.
    with pytest.raises(Exception):
        backup.create(tmp_path, loaded=_loaded(guard.TEST_PREFIX + "x"),
                      run=_never)
