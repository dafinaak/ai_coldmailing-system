"""A job that does nothing useful: the proof that jobs survive being cut off.

Every step waits a moment and then leaves one row in the table
selftest.effect - in a schema of its own, apart from the real tables. The
table has no rule against double rows, on purpose: a step that was done
twice would show.

Used by the tests (tests/test_lead_engine_jobs.py) and by
werkzeuge/lead-engine-kill-test.py, which kills the real worker.
"""
import os
import time

from sqlalchemy import text
from sqlalchemy.orm import Session

from lead_engine import jobs

KIND = "selftest"


def prepare(session: Session):
    """The schema and the table for the effects, if they are missing."""
    session.execute(text("CREATE SCHEMA IF NOT EXISTS selftest"))
    session.execute(text("""
        CREATE TABLE IF NOT EXISTS selftest.effect (
            id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            job_kind  text NOT NULL,
            job_key   text NOT NULL,
            item_key  text NOT NULL,
            pid       integer NOT NULL,
            stored_at timestamptz NOT NULL DEFAULT clock_timestamp()
        )"""))


def enqueue(session: Session, key, steps, sleep_ms=0) -> int:
    """Put `steps` steps into the self-test job `key`; the caller commits."""
    prepare(session)
    return jobs.enqueue(session, KIND, key, (
        (f"{number:04d}", {"sleep_ms": sleep_ms})
        for number in range(1, steps + 1)))


def record(session: Session, item):
    """This step has had its effect: one more row."""
    session.execute(
        text("INSERT INTO selftest.effect (job_kind, job_key, item_key, pid) "
             "VALUES (:kind, :key, :item, :pid)"),
        {"kind": item.job_kind, "key": item.job_key, "item": item.item_key,
         "pid": os.getpid()})


@jobs.handler(KIND)
def step(session: Session, item):
    time.sleep(item.payload.get("sleep_ms", 0) / 1000)
    record(session, item)
    return {"pid": os.getpid()}


def effects(session: Session, key) -> list:
    """The steps that left an effect, one entry per row, oldest first."""
    return list(session.scalars(
        text("SELECT item_key FROM selftest.effect WHERE job_key = :key "
             "ORDER BY id"), {"key": key}))


def report(session: Session, key) -> dict:
    """How one self-test went, in numbers."""
    job = {"kind": KIND, "key": key}
    counted = jobs.progress(session, KIND, key)
    stored = list(session.scalars(
        text("SELECT item_key FROM selftest.effect "
             "WHERE job_kind = :kind AND job_key = :key"), job))
    tries = session.execute(
        text("SELECT attempts::text, count(*) FROM job_item "
             "WHERE job_kind = :kind AND job_key = :key "
             "GROUP BY attempts ORDER BY attempts"), job).all()
    return {"steps": counted["total"], "pending": counted["pending"],
            "done": counted["done"], "failed": counted["failed"],
            # Equal numbers: no step was stored twice.
            "effects": len(stored), "different_effects": len(set(stored)),
            # How many steps were started how often.
            "tries": {started: steps for started, steps in tries}}


def clean(session: Session, key):
    """Remove one self-test, its steps and its effects; the caller commits.

    Touches nothing but the job kind "selftest". When no self-test is left
    at all, the schema goes too.
    """
    job = {"kind": KIND, "key": key}
    session.execute(text("DELETE FROM job_item "
                         "WHERE job_kind = :kind AND job_key = :key"), job)
    if session.scalar(text("SELECT to_regclass('selftest.effect')")) is None:
        return
    session.execute(text("DELETE FROM selftest.effect "
                         "WHERE job_kind = :kind AND job_key = :key"), job)
    left = session.scalar(text(
        "SELECT (SELECT count(*) FROM selftest.effect) + "
        "(SELECT count(*) FROM job_item WHERE job_kind = :kind)"), job)
    if not left:
        session.execute(text("DROP SCHEMA selftest CASCADE"))


def verdict(report: dict, steps: int, done_when_killed: int) -> list:
    """What went wrong in a kill test, from its report; empty: nothing.

    The promise: every step put in is done, exactly once, also though the
    worker was killed in the middle.
    """
    problems = []
    if report["steps"] != steps:
        problems.append(f"{report['steps']} steps in the job, {steps} put in")
    if not 0 < done_when_killed < steps:
        problems.append(f"the worker was not cut off in the middle: "
                        f"{done_when_killed} of {steps} done when killed")
    if report["pending"] or report["done"] != steps:
        problems.append(f"{steps - report['done']} of {steps} steps not done")
    if report["failed"]:
        problems.append(f"{report['failed']} step failed"
                        if report["failed"] == 1
                        else f"{report['failed']} steps failed")
    if report["effects"] != report["different_effects"]:
        problems.append(f"{report['effects'] - report['different_effects']} "
                        "step(s) stored more than once")
    # One kill can cut off the steps that were in work at that moment, once.
    for started in sorted(report["tries"], key=int):
        if int(started) > 2:
            problems.append(f"{report['tries'][started]} step(s) started "
                            f"{started} times")
    return problems
