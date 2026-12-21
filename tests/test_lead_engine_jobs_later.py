"""A step that has to wait for something outside (phase 6, step 1,
21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, V7. A mail server that says
"try again later", a limit per mail domain: the step is not finished and not
failed. What it guards:

- what the handler wrote before waiting is stored, and the step stays
  pending;
- the step comes back after the time it asked for, not before;
- waiting does not count as a try: a step that waits many times is never
  given up for it;
- drain(wait=True) waits for such a step within its time, and ends when no
  step is pending any more.

A file of its own, not tests/test_lead_engine_jobs.py: that one kills
worker processes, which only works on Unix, and these tests run on Windows
as well.
"""
from collections import Counter
import time

import pytest
from sqlalchemy import select, text

from lead_engine import jobs
from lead_engine.models import JobItem
from tests.lead_engine_db import db, migrated_database  # noqa: F401

KIND = "test_later"
SEEN = Counter()


@jobs.handler(KIND)
def _waits_then_finishes(session, item):
    """Writes a mark each time; waits while payload "waits" is above the
    number of marks written for its step."""
    session.execute(text(
        "INSERT INTO suppression_list (kind, value, reason, source) VALUES "
        "('domain', :value, 'test', 'test')"),
        {"value": f"{item.item_key}-{SEEN[item.item_key]}.invalid"})
    SEEN[item.item_key] += 1
    if SEEN[item.item_key] <= item.payload.get("waits", 0):
        return jobs.Later(item.payload.get("seconds", 0),
                          {"why": "a mail server said later"})
    return {"marks": SEEN[item.item_key]}


@pytest.fixture
def session(db):
    SEEN.clear()
    return db


def _steps(session, *pairs):
    jobs.enqueue(session, KIND, "k", pairs)
    session.commit()


def _item(session, key):
    session.expire_all()
    return session.scalars(select(JobItem).where(
        JobItem.job_kind == KIND, JobItem.item_key == key)).one()


def _marks(session):
    return session.scalar(text("SELECT count(*) FROM suppression_list"))


def test_a_step_that_waits_keeps_what_it_wrote_and_stays_pending(session):
    _steps(session, ("a", {"waits": 1, "seconds": 3600}))

    outcome = jobs.work_one(session, KIND, "k")

    item = _item(session, "a")
    assert outcome == "later"
    assert item.status == "pending"
    assert item.result == {"waiting": {"why": "a mail server said later"}}
    assert _marks(session) == 1                     # the write is stored
    # Not before the hour it asked for:
    assert jobs.work_one(session, KIND, "k") is None
    assert jobs.next_ready_in(session, KIND, "k") > 3500


def test_waiting_is_not_a_try_and_never_gives_a_step_up(session):
    _steps(session, ("a", {"waits": jobs.MAX_ATTEMPTS + 3, "seconds": 0}))

    outcomes = jobs.drain(session, KIND, "k")

    item = _item(session, "a")
    assert outcomes == Counter(later=jobs.MAX_ATTEMPTS + 3, done=1)
    assert item.status == "done"
    assert item.attempts == 1
    assert item.result == {"marks": jobs.MAX_ATTEMPTS + 4}
    assert _marks(session) == jobs.MAX_ATTEMPTS + 4


def test_drain_without_wait_leaves_a_waiting_step_for_the_next_start(session):
    _steps(session, ("a", {"waits": 1, "seconds": 2}), ("b", {}))

    outcomes = jobs.drain(session, KIND, "k")

    assert outcomes == Counter(later=1, done=1)
    assert _item(session, "a").status == "pending"
    assert jobs.progress(session, KIND, "k")["pending"] == 1


def test_drain_with_wait_waits_for_the_step_within_its_time(session):
    _steps(session, ("a", {"waits": 1, "seconds": 2}))
    started = time.monotonic()

    outcomes = jobs.drain(session, KIND, "k", seconds=30, wait=True)

    assert outcomes == Counter(later=1, done=1)
    assert _item(session, "a").status == "done"
    assert 1.5 <= time.monotonic() - started < 25


def test_drain_with_wait_ends_when_the_wait_is_longer_than_its_time(session):
    _steps(session, ("a", {"waits": 1, "seconds": 3600}))
    started = time.monotonic()

    outcomes = jobs.drain(session, KIND, "k", seconds=3, wait=True)

    assert outcomes == Counter(later=1)
    assert time.monotonic() - started < 3
    assert _item(session, "a").status == "pending"


def test_drain_with_wait_stops_when_asked(session):
    _steps(session, ("a", {"waits": 1, "seconds": 2}))
    asked = []

    def stop():
        asked.append(True)
        return len(asked) > 1

    outcomes = jobs.drain(session, KIND, "k", seconds=30, wait=True,
                          should_stop=stop)

    assert outcomes == Counter(later=1)
    assert _item(session, "a").status == "pending"


def test_a_step_cannot_wait_for_less_than_no_time():
    with pytest.raises(ValueError):
        jobs.Later(-1)


def test_nothing_pending_means_nothing_to_wait_for(session):
    assert jobs.next_ready_in(session, KIND, "k") is None
