"""Background jobs of the Lead Engine: cut off anywhere, they go on.

A job is a list of steps in the table job_item. The promise, which every
later phase builds on (a month of Common Crawl pages is a job of a million
steps):

- a step whose work is in the database is stored exactly once: its writes
  and its "done" mark are one transaction, so there is never one without
  the other - also when the worker is killed in the middle;
- a step that fails is tried again later, a few times, and then given up,
  so that one broken page does not hold up the other 999.999;
- a step that takes the whole worker down with it is given up as well,
  instead of being started for ever;
- two workers never do the same step.

The tests use a database of their own (tests/lead_engine_db.py) and skip
when the server is not running. Two of them start a worker as a process of
its own (tests/lead_engine_job_worker.py) and kill it.
"""
from collections import Counter
from pathlib import Path
import os
import signal
import subprocess
import sys
import threading
import time

import pytest
import sqlalchemy as sa
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from lead_engine import jobs, selftest
from lead_engine.models import JobItem
from tests import lead_engine_job_worker  # noqa: F401  (its kinds of steps)
from tests.lead_engine_db import (  # noqa: F401
    db, empty_database, migrated_database)

ROOT = Path(__file__).resolve().parent.parent
KILLED = -signal.SIGKILL


@pytest.fixture
def session(db):
    selftest.prepare(db)
    db.execute(text("TRUNCATE selftest.effect"))
    db.commit()
    return db


def _steps(session, kind, key, *pairs):
    added = jobs.enqueue(session, kind, key, pairs)
    session.commit()
    return added


def _items(session, kind, key):
    session.expire_all()
    return {item.item_key: item for item in session.scalars(
        select(JobItem).where(JobItem.job_kind == kind,
                              JobItem.job_key == key))}


def _make_ready(session):
    """The wait before the next try is over."""
    session.execute(sa.update(JobItem).where(JobItem.status == "pending")
                    .values(not_before=None))
    session.commit()


@pytest.fixture
def start_worker(migrated_database):
    """Starts the test worker as a process of its own, on the test
    database. A worker a test leaves running is killed afterwards, so it
    cannot hold up the next test."""
    started = []

    def start(kind, key, *more):
        started.append(subprocess.Popen(
            [sys.executable, "-m", "tests.lead_engine_job_worker", kind, key,
             *more],
            cwd=ROOT, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, "LEAD_ENGINE_DB_NAME":
                 make_url(migrated_database).database}))
        return started[-1]

    yield start
    for process in started:
        if process.poll() is None:
            process.kill()
            process.communicate()


def _wait_until(reached, process, seconds=60):
    end = time.monotonic() + seconds
    while not reached():
        assert process.poll() is None, (
            f"the worker ended early: {process.communicate()[1]}")
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.01)


# ------------------------------------------------------------- the basics

def test_steps_are_put_in_once(session):
    assert _steps(session, "selftest", "a", ("1", {}), ("2", {})) == 2

    assert _steps(session, "selftest", "a", ("2", {}), ("3", {})) == 1
    assert jobs.progress(session, "selftest", "a") == {
        "pending": 3, "done": 0, "failed": 0, "total": 3}


def test_a_job_is_worked_to_its_end(session):
    selftest.enqueue(session, "a", steps=5)
    session.commit()

    assert jobs.drain(session, "selftest", "a") == Counter(done=5)

    assert jobs.progress(session, "selftest", "a") == {
        "pending": 0, "done": 5, "failed": 0, "total": 5}
    assert selftest.effects(session, "a") == ["0001", "0002", "0003", "0004",
                                              "0005"]
    for item in _items(session, "selftest", "a").values():
        assert (item.status, item.attempts) == ("done", 1)
        assert item.finished_at is not None and item.not_before is None
        assert item.result == {"pid": os.getpid()}


def test_putting_a_step_in_again_does_not_start_it_again(session):
    selftest.enqueue(session, "a", steps=2)
    session.commit()
    jobs.drain(session, "selftest", "a")

    assert selftest.enqueue(session, "a", steps=3) == 1     # only "0003" is new
    session.commit()
    assert jobs.drain(session, "selftest", "a") == Counter(done=1)

    assert selftest.effects(session, "a") == ["0001", "0002", "0003"]


def test_where_nothing_is_ready_nothing_is_done(session):
    assert jobs.work_one(session, "selftest", "nothing-here") is None
    assert jobs.drain(session, "selftest", "nothing-here") == Counter()


def test_one_job_does_not_take_the_steps_of_another(session):
    selftest.enqueue(session, "a", steps=2)
    selftest.enqueue(session, "b", steps=3)
    session.commit()

    jobs.drain(session, "selftest", "a")

    assert jobs.progress(session, "selftest", "a")["done"] == 2
    assert jobs.progress(session, "selftest", "b")["pending"] == 3


def test_a_kind_nobody_knows_is_left_alone(session):
    _steps(session, "no.such.kind", "a", ("1", {}))

    with pytest.raises(jobs.UnknownKind, match="no.such.kind"):
        jobs.drain(session, "no.such.kind", "a")

    assert _items(session, "no.such.kind", "a")["1"].attempts == 0


def test_the_jobs_with_a_step_ready_now_are_listed(session):
    selftest.enqueue(session, "ready", steps=2)
    selftest.enqueue(session, "finished", steps=1)
    _steps(session, "test.fails", "waiting", ("1", {}))
    session.commit()
    jobs.drain(session, "selftest", "finished")
    jobs.drain(session, "test.fails", "waiting")    # failed once: now it waits

    assert jobs.waiting(session) == [("selftest", "ready")]

    _make_ready(session)
    assert jobs.waiting(session) == [("selftest", "ready"),
                                     ("test.fails", "waiting")]


# ---------------------------------------------- the self-test tidies up

def test_the_self_test_says_how_it_went(session):
    selftest.enqueue(session, "a", steps=3)
    session.commit()
    jobs.work_one(session, "selftest", "a")

    assert selftest.report(session, "a") == {
        "steps": 3, "pending": 2, "done": 1, "failed": 0,
        "effects": 1, "different_effects": 1, "tries": {"0": 2, "1": 1}}


def test_the_self_test_removes_only_what_it_made(session):
    selftest.enqueue(session, "a", steps=3)
    selftest.enqueue(session, "another-run", steps=1)
    _steps(session, "test.fails", "a", ("not-a-self-test", {}))
    session.commit()
    jobs.drain(session, "selftest", "a")
    jobs.drain(session, "selftest", "another-run")

    selftest.clean(session, "a")
    session.commit()

    assert jobs.progress(session, "selftest", "a")["total"] == 0
    assert selftest.effects(session, "a") == []
    assert jobs.progress(session, "selftest", "another-run")["done"] == 1
    assert selftest.effects(session, "another-run") == ["0001"]
    assert jobs.progress(session, "test.fails", "a")["total"] == 1

    selftest.clean(session, "another-run")
    session.commit()

    # Nothing of any self-test is left: its schema goes too.
    assert session.scalar(text("SELECT to_regnamespace('selftest')")) is None
    assert jobs.progress(session, "test.fails", "a")["total"] == 1


GOOD = {"steps": 200, "pending": 0, "done": 200, "failed": 0,
        "effects": 200, "different_effects": 200, "tries": {"1": 199, "2": 1}}


def test_a_kill_test_that_went_well_has_nothing_to_say():
    assert selftest.verdict(GOOD, steps=200, done_when_killed=73) == []


@pytest.mark.parametrize("change, done_when_killed, says", [
    ({"pending": 1, "done": 199, "effects": 199, "different_effects": 199},
     73, "1 of 200 steps not done"),
    ({"effects": 201}, 73, "stored more than once"),
    ({"failed": 1, "done": 199}, 73, "1 step failed"),
    ({"steps": 199}, 73, "199 steps in the job, 200 put in"),
    ({"tries": {"1": 198, "2": 1, "3": 1}}, 73, "started 3 times"),
    ({}, 0, "not cut off in the middle"),
    ({}, 200, "not cut off in the middle"),
])
def test_a_kill_test_names_what_went_wrong(change, done_when_killed, says):
    problems = selftest.verdict({**GOOD, **change}, steps=200,
                                done_when_killed=done_when_killed)

    assert any(says in problem for problem in problems), problems


# ------------------------------------------------------- steps that fail

def test_a_failed_step_takes_its_writes_back_and_waits_for_a_new_try(session):
    _steps(session, "test.fails_twice", "a", ("1", {}))

    assert jobs.drain(session, "test.fails_twice", "a") == Counter(retry=1)

    item = _items(session, "test.fails_twice", "a")["1"]
    assert (item.status, item.attempts) == ("pending", 1)
    assert item.last_error == "ValueError: try 1 did not work"
    assert selftest.effects(session, "a") == []     # written before the error
    waits = session.scalar(select(
        sa.func.extract("epoch", JobItem.not_before - sa.func.now())))
    assert 0 < waits <= jobs.wait_seconds(1)


def test_a_step_that_works_at_the_third_try_is_stored_once(session):
    _steps(session, "test.fails_twice", "a", ("1", {}))

    outcomes = []
    for _ in range(3):
        outcomes.append(jobs.work_one(session, "test.fails_twice", "a"))
        _make_ready(session)

    assert outcomes == ["retry", "retry", "done"]
    item = _items(session, "test.fails_twice", "a")["1"]
    assert (item.status, item.attempts) == ("done", 3)
    assert item.result == {"worked_at_try": 3}
    assert item.last_error is None
    assert selftest.effects(session, "a") == ["1"]


def test_a_step_that_always_fails_is_given_up_and_the_rest_goes_on(session):
    _steps(session, "test.fails", "a", ("broken", {}))
    selftest.enqueue(session, "a", steps=3)
    session.commit()

    outcomes = []
    for _ in range(4):
        outcomes.append(jobs.work_one(session, "test.fails", "a",
                                      max_attempts=3))
        _make_ready(session)
    jobs.drain(session, "selftest", "a")

    assert outcomes == ["retry", "retry", "failed", None]
    item = _items(session, "test.fails", "a")["broken"]
    assert (item.status, item.attempts) == ("failed", 3)
    assert item.last_error == "ValueError: this page is not HTML"
    assert item.finished_at is not None
    assert jobs.progress(session, "test.fails", "a") == {
        "pending": 0, "done": 0, "failed": 1, "total": 1}
    assert jobs.progress(session, "selftest", "a")["done"] == 3


def test_the_wait_grows_with_every_failed_try_up_to_a_limit():
    waits = [jobs.wait_seconds(attempt) for attempt in range(1, 30)]

    assert waits[0] > 0
    assert waits == sorted(waits)
    assert waits[1] > waits[0]
    assert waits[-1] == waits[-2] == jobs.LONGEST_WAIT_SECONDS


def test_losing_the_database_in_the_middle_is_not_the_fault_of_the_step(
        session):
    _steps(session, "test.loses_the_database", "a", ("1", {}))

    with pytest.raises(sa.exc.DBAPIError):
        jobs.drain(session, "test.loses_the_database", "a")

    # Tried once, nothing stored, no error held against it, not given up.
    item = _items(session, "test.loses_the_database", "a")["1"]
    assert (item.status, item.attempts, item.last_error) == (
        "pending", 1, None)
    assert selftest.effects(session, "a") == []

    _make_ready(session)
    assert jobs.drain(session, "test.loses_the_database", "a") == Counter(
        done=1)
    assert selftest.effects(session, "a") == ["1"]


def test_a_handler_that_ends_the_transaction_itself_is_stopped_at_once(session):
    # Its writes are stored and the "done" mark is not: a second try would
    # store them twice. So there is no second try.
    _steps(session, "test.commits", "a", ("1", {}))

    assert jobs.drain(session, "test.commits", "a") == Counter(failed=1)

    item = _items(session, "test.commits", "a")["1"]
    assert (item.status, item.attempts) == ("failed", 1)
    assert "ended the transaction itself" in item.last_error


# -------------------------------------------------- more than one worker

def test_two_workers_never_do_the_same_step(session, migrated_database):
    selftest.enqueue(session, "a", steps=80, sleep_ms=5)
    session.commit()
    engine = sa.create_engine(migrated_database)
    start = threading.Barrier(2)
    done, errors = [], []

    def worker():
        try:
            with Session(engine) as own:
                start.wait(timeout=30)
                done.append(jobs.drain(own, "selftest", "a")["done"])
        except Exception as error:      # shown by the assert below
            errors.append(error)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    engine.dispose()

    assert errors == []
    assert sum(done) == 80 and min(done) > 0, done    # both really worked
    effects = selftest.effects(session, "a")
    assert len(effects) == 80 and len(set(effects)) == 80
    assert {item.attempts
            for item in _items(session, "selftest", "a").values()} == {1}


# ------------------------------------------------ a worker that is killed

def test_a_worker_killed_in_the_middle_loses_nothing_and_repeats_nothing(
        session, start_worker):
    selftest.enqueue(session, "kill", steps=200, sleep_ms=10)
    session.commit()

    first = start_worker("selftest", "kill", "--lease", "1")
    try:
        _wait_until(lambda: jobs.progress(session, "selftest", "kill")["done"]
                    >= 40, first)
    finally:
        first.kill()                    # SIGKILL: no goodbye, no cleaning up
        first.communicate()
    assert first.returncode == KILLED

    done_when_killed = jobs.progress(session, "selftest", "kill")["done"]
    assert 40 <= done_when_killed < 200             # cut off in the middle
    assert len(selftest.effects(session, "kill")) == done_when_killed

    second = start_worker("selftest", "kill", "--lease", "1")
    _, complaints = second.communicate(timeout=120)
    assert second.returncode == 0, complaints

    effects = selftest.effects(session, "kill")
    assert len(effects) == 200 and len(set(effects)) == 200
    assert jobs.progress(session, "selftest", "kill") == {
        "pending": 0, "done": 200, "failed": 0, "total": 200}
    tries = Counter(item.attempts for item in
                    _items(session, "selftest", "kill").values())
    # At most the one step the worker was in when it was killed was started
    # a second time - and stored once all the same.
    assert set(tries) <= {1, 2} and tries[2] <= 1, tries


def test_a_step_that_kills_the_worker_every_time_is_given_up(
        session, start_worker):
    _steps(session, "test.dies", "poison",
           ("0001", {}), ("0002", {"die": True}), ("0003", {}))

    endings = []
    for _ in range(6):
        worker = start_worker("test.dies", "poison", "--lease", "0.2",
                              "--max-attempts", "3")
        _, complaints = worker.communicate(timeout=120)
        endings.append(worker.returncode)
        if worker.returncode == 0:
            break

    # Three tries, the worker dead each time; the fourth worker gives the
    # step up and finishes the job.
    assert endings == [KILLED, KILLED, KILLED, 0], complaints
    items = _items(session, "test.dies", "poison")
    assert {key: item.status for key, item in items.items()} == {
        "0001": "done", "0002": "failed", "0003": "done"}
    assert items["0002"].attempts == 3
    assert "worker stopped" in items["0002"].last_error
    assert selftest.effects(session, "poison") == ["0001", "0003"]


def test_what_a_handler_stores_outside_its_session_is_not_protected(
        session, start_worker):
    # The other side of the promise, and the proof that a double effect
    # would show in these tests: only what goes through the session of the
    # step is stored exactly once.
    _steps(session, "test.writes_outside", "outside", ("1", {}))

    endings = []
    for _ in range(2):
        worker = start_worker("test.writes_outside", "outside",
                              "--lease", "0.2")
        worker.communicate(timeout=120)
        endings.append(worker.returncode)

    assert endings == [KILLED, 0]
    item = _items(session, "test.writes_outside", "outside")["1"]
    assert (item.status, item.attempts) == ("done", 2)
    assert selftest.effects(session, "outside") == ["1", "1"]   # twice


def test_the_test_worker_refuses_a_database_that_is_not_a_test_database():
    worker = subprocess.run(
        [sys.executable, "-m", "tests.lead_engine_job_worker", "selftest",
         "a"], cwd=ROOT, text=True, capture_output=True, timeout=120,
        env={**os.environ, "LEAD_ENGINE_DB_NAME": "lead_engine",
             "LEAD_ENGINE_DB_PASSWORD": "x",
             "LEAD_ENGINE_DB_HOST": "host-that-is-never-asked.invalid"})

    assert worker.returncode == 2
    assert "not a test database" in worker.stderr
