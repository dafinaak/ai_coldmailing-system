"""The worker of the Lead Engine: Celery wakes it up, the database decides.

lead_engine/jobs.py holds the jobs; this is the thin part around it. Every
few seconds a "tick" looks into the database and sends one short "drain"
message for every job that has a step ready. Redis only carries those
messages: when it loses them, the next tick sends them again.

Redis is not open to this machine (it has no password, so it stays inside
the Docker network). What needs Redis is therefore tested here with a
stand-in, and for real by werkzeuge/lead-engine-kill-test.py and by
/health of the running stack.
"""
from sqlalchemy import text
from sqlalchemy.engine import make_url
import pytest

from lead_engine import jobs, selftest, settings, worker
from tests.lead_engine_db import (  # noqa: F401
    db, empty_database, migrated_database)


class Memory:
    """Stands in for Redis: remembers what was set."""

    def __init__(self):
        self.values, self.lifetimes = {}, {}

    def set(self, key, value, ex=None):
        self.values[key], self.lifetimes[key] = str(value).encode(), ex

    def get(self, key):
        return self.values.get(key)


@pytest.fixture
def session(db):
    selftest.prepare(db)
    db.execute(text("TRUNCATE selftest.effect"))
    db.commit()
    return db


@pytest.fixture
def on_the_test_database(migrated_database, monkeypatch):
    """What the worker opens by itself is the test database."""
    monkeypatch.setenv("LEAD_ENGINE_DB_NAME",
                       make_url(migrated_database).database)


def _settings_or_skip():
    try:
        return settings.load()
    except settings.SettingsError as error:
        pytest.skip(f"Lead Engine settings: {error}")


# ------------------------------------------------------------ the settings

def test_the_tick_comes_every_few_seconds_and_does_not_pile_up():
    _settings_or_skip()
    tick = worker.app.conf.beat_schedule["tick"]

    assert tick["task"] == worker.tick.name == "lead_engine.worker.tick"
    assert 0 < tick["schedule"] == worker.TICK_SECONDS <= 30
    # A tick nobody had time for is thrown away, not done later in a heap.
    assert tick["options"]["expires"] == worker.TICK_SECONDS


def test_redis_only_carries_messages_and_keeps_no_results():
    loaded = _settings_or_skip()

    assert worker.app.conf.broker_url == loaded.redis_url
    assert worker.app.conf.result_backend is None
    assert worker.app.conf.task_ignore_result is True


def test_the_worker_knows_the_self_test():
    assert "selftest" in jobs.kinds()
    assert worker.drain.name == "lead_engine.worker.drain"


# ------------------------------------------------------------------- work

def test_only_jobs_this_worker_can_do_are_due(session):
    selftest.enqueue(session, "a", steps=2)
    jobs.enqueue(session, "a.kind.from.another.version", "b", [("1", {})])
    session.commit()

    assert worker.due(session) == [("selftest", "a")]


def test_a_drain_works_the_job_in_the_database(session, on_the_test_database):
    selftest.enqueue(session, "a", steps=3)
    session.commit()

    assert worker.drain.run("selftest", "a") == {"done": 3}

    assert jobs.progress(session, "selftest", "a")["done"] == 3
    assert selftest.effects(session, "a") == ["0001", "0002", "0003"]


def test_a_drain_stops_taking_new_steps_when_its_time_is_up(
        session, on_the_test_database, monkeypatch):
    monkeypatch.setattr(worker, "DRAIN_SECONDS", 0.2)
    selftest.enqueue(session, "a", steps=40, sleep_ms=50)   # 2 s of work
    session.commit()

    done = worker.drain.run("selftest", "a")["done"]

    assert 1 <= done < 40
    assert jobs.progress(session, "selftest", "a")["pending"] == 40 - done


def test_a_tick_sends_one_drain_for_every_due_job(
        session, on_the_test_database, monkeypatch):
    selftest.enqueue(session, "a", steps=2)
    selftest.enqueue(session, "b", steps=1)
    session.commit()
    memory, sent = Memory(), []
    monkeypatch.setattr(worker, "_redis", lambda: memory)
    monkeypatch.setattr(worker.drain, "apply_async",
                        lambda args, **options: sent.append((args, options)))

    assert worker.tick.run() == 2

    assert sent == [(("selftest", "a"), {"expires": worker.TICK_SECONDS}),
                    (("selftest", "b"), {"expires": worker.TICK_SECONDS})]
    assert worker.seconds_since_sign_of_life(memory) < 5


# ---------------------------------------------------------- sign of life

def test_a_sign_of_life_is_read_back_as_seconds_ago():
    memory = Memory()
    assert worker.seconds_since_sign_of_life(memory) is None    # never seen

    worker.sign_of_life(memory, now=1_000.0)

    assert worker.seconds_since_sign_of_life(memory, now=1_012.5) == 12.5
    # Redis forgets it by itself, so a worker that is gone does not look
    # alive for ever.
    assert memory.lifetimes[worker.SIGN_OF_LIFE] == worker.SIGN_OF_LIFE_KEPT
    assert worker.SIGN_OF_LIFE_KEPT > worker.SILENT_AFTER_SECONDS > (
        2 * worker.TICK_SECONDS)
