"""Tests never reach the old chain's real Postgres (16.12.2026).

The guard itself lives in tests/old_postgres_guard.py and is switched on
by tests/conftest.py before any test runs.
"""
import os

import pytest

from tests import old_postgres_guard as guard

REAL = "postgresql://coldmail@127.0.0.1:5433/coldmail"


def test_the_old_addresses_point_at_a_closed_port():
    environ = {"POSTGRES_URL": REAL, "POSTGRES_SYNC_URL": REAL,
               "POSTGRES_READ_URL": REAL}

    assert guard.close_old_postgres(environ) is True

    assert environ == {name: guard.CLOSED for name in guard.NAMES}


def test_addresses_missing_from_the_shell_are_closed_too():
    """Missing is not safe: the tests would then take them from .env."""
    environ = {}

    guard.close_old_postgres(environ)

    assert environ == {name: guard.CLOSED for name in guard.NAMES}


def test_other_variables_stay_as_they_are():
    environ = {"POSTGRES_URL": REAL, "ANTHROPIC_API_KEY": "key",
               "LEAD_ENGINE_DB_PORT": "5435"}

    guard.close_old_postgres(environ)

    assert environ["ANTHROPIC_API_KEY"] == "key"
    assert environ["LEAD_ENGINE_DB_PORT"] == "5435"
    assert set(environ) == {"ANTHROPIC_API_KEY", "LEAD_ENGINE_DB_PORT",
                            *guard.NAMES}


@pytest.mark.parametrize("answer", ["1"])
def test_whoever_asks_on_purpose_keeps_the_addresses(answer):
    environ = {guard.OPT_IN: answer, "POSTGRES_URL": REAL}

    assert guard.close_old_postgres(environ) is False

    assert environ == {guard.OPT_IN: answer, "POSTGRES_URL": REAL}


@pytest.mark.parametrize("answer", ["", "0", "no", "yes", "true", " 1"])
def test_anything_but_the_exact_answer_keeps_the_guard_on(answer):
    environ = {guard.OPT_IN: answer, "POSTGRES_URL": REAL}

    assert guard.close_old_postgres(environ) is True

    assert environ["POSTGRES_URL"] == guard.CLOSED


def test_the_closed_port_really_refuses():
    psycopg = pytest.importorskip("psycopg")

    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(guard.CLOSED, connect_timeout=3).close()


def test_this_test_session_cannot_reach_the_old_database():
    """The guard is switched on - not only written."""
    if os.environ.get(guard.OPT_IN) == "1":
        pytest.skip(f"{guard.OPT_IN}=1: the old tests were asked for")

    for name in guard.NAMES:
        assert os.environ.get(name) == guard.CLOSED, name


def test_the_old_tests_read_the_closed_address_too():
    """They read the shell first and .env only after it - so the closed
    address wins over the real one in .env."""
    if os.environ.get(guard.OPT_IN) == "1":
        pytest.skip(f"{guard.OPT_IN}=1: the old tests were asked for")
    pytest.importorskip("psycopg")
    from tests.postgres.conftest import _url

    for name in guard.NAMES:
        assert _url(name) == guard.CLOSED, name
