"""The worker: Celery wakes it up, the database tells it what to do.

    celery --app lead_engine.worker worker --beat ...

(service "worker" in deploy/docker-compose.lead-engine.yml)

Every TICK_SECONDS the built-in clock ("beat") sends a tick. The tick looks
into the database and sends one "drain" message for every job that has a
step ready. A drain does steps of that job for a few seconds and ends. So
no message lives long and none matters: a lost one is sent again by the
next tick. What was done and what is left, only the database knows
(lead_engine/jobs.py).

The tick also leaves a sign of life in Redis, which /health reads. It
shows that the clock, Redis and a working process are all there.

The clock runs inside the one worker container. When more workers are
started one day, the clock moves into a container of its own: two clocks
would send every tick twice - harmless, but for nothing.
"""
import logging
import time

from celery import Celery
import redis

from lead_engine import db, jobs, settings
from lead_engine import selftest  # noqa: F401  (brings its kind of job)

log = logging.getLogger(__name__)

TICK_SECONDS = 10
# A drain takes no new step after this long; the step it is in is finished.
DRAIN_SECONDS = 10
# Celery kills a process whose task runs longer than this: one step that
# hangs must not block the worker for ever. The step then counts as tried,
# and jobs.py gives it up after jobs.MAX_ATTEMPTS such tries.
TASK_LIMIT_SECONDS = 900
QUEUE = "lead-engine"

SIGN_OF_LIFE = "lead-engine:worker:sign-of-life"
# No sign for this long: /health says the worker is gone. Three ticks may
# be missed (a restart, a busy moment) before anybody is alarmed.
SILENT_AFTER_SECONDS = 45
# Redis forgets the sign by itself after this long.
SIGN_OF_LIFE_KEPT = 120

app = Celery("lead_engine")


def _late_settings() -> dict:
    """Read when Celery first needs them, not when this file is imported:
    importing must not fail where there is no .env."""
    return {
        "broker_url": settings.load().redis_url,
        # Redis only carries messages. Results are in the database.
        "result_backend": None,
        "task_ignore_result": True,
        "task_default_queue": QUEUE,
        "broker_connection_retry_on_startup": True,
        # A process takes one message at a time, so a tick is not stuck
        # behind messages another process could have done.
        "worker_prefetch_multiplier": 1,
        "task_time_limit": TASK_LIMIT_SECONDS,
        "timezone": "UTC",
        "beat_schedule": {"tick": {
            "task": "lead_engine.worker.tick",
            "schedule": TICK_SECONDS,
            # A tick nobody had time for is thrown away.
            "options": {"expires": TICK_SECONDS}}},
    }


app.add_defaults(_late_settings)


def _redis():
    return redis.Redis.from_url(settings.load().redis_url, socket_timeout=3,
                                socket_connect_timeout=3)


def sign_of_life(client, now=None):
    """Note in Redis that the worker was alive just now."""
    client.set(SIGN_OF_LIFE, repr(time.time() if now is None else now),
               ex=SIGN_OF_LIFE_KEPT)


def seconds_since_sign_of_life(client, now=None):
    """How long ago the worker was last seen; None when never (or too long
    ago for Redis to remember)."""
    seen = client.get(SIGN_OF_LIFE)
    if seen is None:
        return None
    return (time.time() if now is None else now) - float(seen)


_unknown_kinds = set()


def due(session) -> list:
    """The jobs with a step ready now that this worker has a handler for."""
    known = set(jobs.kinds())
    ready = jobs.waiting(session)
    for kind, _key in ready:
        if kind not in known and kind not in _unknown_kinds:
            _unknown_kinds.add(kind)        # said once, not at every tick
            log.warning("steps of the job kind %r are waiting, and this "
                        "worker has no handler for it", kind)
    return [job for job in ready if job[0] in known]


@app.task(name="lead_engine.worker.tick")
def tick() -> int:
    """Leave a sign of life and wake a drain for every job that is due."""
    sign_of_life(_redis())
    with db.session() as session:
        jobs_due = due(session)
    for job in jobs_due:
        drain.apply_async(job, expires=TICK_SECONDS)
    return len(jobs_due)


@app.task(name="lead_engine.worker.drain")
def drain(kind, key) -> dict:
    """Do steps of one job for a few seconds."""
    with db.session() as session:
        return dict(jobs.drain(session, kind, key, seconds=DRAIN_SECONDS))
