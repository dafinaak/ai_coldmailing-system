"""A worker for the job tests, started as a process of its own so that a
test can kill it.

    python -m tests.lead_engine_job_worker KIND KEY [--lease SECONDS]
                                                    [--max-attempts N]

It works one job until no step of it is pending any more.

Which database: the name in LEAD_ENGINE_DB_NAME, which the test sets to its
own test database. Every other database is refused, because the kinds of
steps below break things on purpose.
"""
import argparse
import os
import signal
import sys
import time

from sqlalchemy import text

from lead_engine import db, jobs, selftest, settings
from tests.lead_engine_db import TEST_PREFIX


@jobs.handler("test.fails")
def fails(session, item):
    selftest.record(session, item)      # has to be taken back
    raise ValueError("this page is not HTML")


@jobs.handler("test.fails_twice")
def fails_twice(session, item):
    selftest.record(session, item)
    if item.attempts < 3:
        raise ValueError(f"try {item.attempts} did not work")
    return {"worked_at_try": item.attempts}


@jobs.handler("test.dies")
def dies(session, item):
    """Takes the whole worker down with it, the way a crash in a C library
    or a hard time limit would."""
    selftest.record(session, item)
    if item.payload.get("die"):
        session.flush()
        os.kill(os.getpid(), signal.SIGKILL)


@jobs.handler("test.commits")
def commits(session, item):
    selftest.record(session, item)
    session.commit()                    # not a handler's business


@jobs.handler("test.loses_the_database")
def loses_the_database(session, item):
    """At the first try the connection is cut under the step, the way a
    restart of the database would."""
    selftest.record(session, item)
    if item.attempts == 1:
        session.execute(text("SELECT pg_terminate_backend(pg_backend_pid())"))


@jobs.handler("test.writes_outside")
def writes_outside(session, item):
    """Breaks the first rule for handlers: it stores through a session of
    its own. The first try then dies before the step is marked done."""
    with db.session() as other:
        selftest.record(other, item)
        other.commit()
    if item.attempts == 1:
        os.kill(os.getpid(), signal.SIGKILL)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("kind")
    parser.add_argument("key")
    parser.add_argument("--lease", type=float, default=jobs.LEASE_SECONDS)
    parser.add_argument("--max-attempts", type=int, default=jobs.MAX_ATTEMPTS)
    asked = parser.parse_args(argv)

    database = settings.load().db_name
    if not database.startswith(TEST_PREFIX):
        print(f"refused: {database!r} is not a test database",
              file=sys.stderr)
        return 2

    with db.session() as session:
        while jobs.progress(session, asked.kind, asked.key)["pending"]:
            done = jobs.drain(session, asked.kind, asked.key,
                              lease_seconds=asked.lease,
                              max_attempts=asked.max_attempts)
            if not done:
                time.sleep(0.05)        # a step is waiting for its turn
    return 0


if __name__ == "__main__":
    sys.exit(main())
