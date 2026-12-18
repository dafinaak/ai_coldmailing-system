"""Tests never reach the old chain's real Postgres (16.12.2026).

The old Postgres tests (tests/postgres/, tests/betrieb_hilfe.py and the
store tests) connect to whatever POSTGRES_URL, POSTGRES_SYNC_URL and
POSTGRES_READ_URL name - from the shell, else from .env. On the Mac that
is coldmail-postgres, the old chain's real database, and some of these
tests insert and delete test firms in its real tables. On 16.12.2026 the
whole suite was once run like that by mistake.

So tests/conftest.py calls close_old_postgres() before any test runs. All
three addresses then point at a closed port, and the old Postgres tests
skip themselves, as they do whenever no Postgres is reachable. Code that
loads .env never overwrites a value that is already set, so the closed
address wins.

Whoever wants the old Postgres tests on purpose sets
COLDMAIL_TESTS_MAY_USE_OLD_POSTGRES=1 - knowing that they then run
against whatever database the addresses name. Dafina's word, 16.12.2026:
the tests must not reach the old database, also when someone forgets the
safe command.
"""
CLOSED = "postgresql://nobody@127.0.0.1:1/not_the_old_database"
NAMES = ("POSTGRES_URL", "POSTGRES_SYNC_URL", "POSTGRES_READ_URL")
OPT_IN = "COLDMAIL_TESTS_MAY_USE_OLD_POSTGRES"


def close_old_postgres(environ) -> bool:
    """Points the old addresses at a closed port, unless someone asked
    for the old tests with exactly OPT_IN=1. True if it closed them."""
    if environ.get(OPT_IN) == "1":
        return False
    for name in NAMES:
        environ[name] = CLOSED
    return True
