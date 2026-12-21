"""Background jobs that go on where they were cut off.

A job is a list of steps in the table job_item, named by its kind (what is
done: which handler) and its key (which run of it). The database is the
only place that knows how far a job is. Redis and Celery only wake the
worker up (lead_engine/worker.py); when they lose everything, nothing is
lost.

How one step is done (work_one):

1. Claim. In a short transaction of its own the worker picks the first
   pending step nobody else is holding, counts the try, and hides the step
   from everybody else for a while (the lease). This is stored at once, so
   a step that takes the worker down with it still counts as tried.
2. Work. In a second transaction the worker locks the step, lets the
   handler do its writes and marks the step done. One transaction: the
   writes and the mark are stored together or not at all.

What follows from this:

- The worker is killed, anywhere: what the step had written is gone with
  the open transaction, the step is still pending, and after the lease
  whoever comes next does it again. Stored exactly once.
- The handler fails: its writes are taken back, the error is kept at the
  step, and the step waits, longer after every failed try. After
  MAX_ATTEMPTS tries it is given up (status "failed") and the job goes on
  without it.
- A step that was started MAX_ATTEMPTS times and never answered is given
  up as well. Without this, one step that crashes the worker would be
  started for ever and hold up everything behind it.
- Two workers: the claim skips what another worker is holding, so nobody
  waits for anybody and no step is done twice. A step that takes longer
  than the lease is still safe: while its worker lives, the step stays
  locked.

"Exactly once" is about what a handler writes into this database. What it
does outside (fetching a page, asking Reacher) happens again when the
worker dies after the call and before the end of the transaction. Calls
like that have to be harmless to repeat.

Rules for a handler - handler(session, item) -> dict or None or Later:

- it writes through the session it is given, and nowhere else;
- it never commits and never rolls back: the transaction belongs to the
  step. A handler that does is stopped at once and not tried again;
- item.payload is what was put in, item.attempts the number of this try;
- what it returns is kept at the step as its result.
- It returns Later(seconds) when the step is not finished and has to wait
  for something outside - a mail server that said "try again later", a
  limit per mail domain (phase 6, 21.12.2026). What it wrote is stored with
  the step still pending; the step comes back after that many seconds, and
  the try does not count: waiting is not failing. A handler that returns
  Later has to have moved on - written what it did - or it would come back
  to the same place for ever.
"""
from collections import Counter
from datetime import timedelta
from itertools import batched
import logging
import time

from sqlalchemy import DateTime, event, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from lead_engine.models import JobItem

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
# How long a started step is hidden from everybody else. Only a worker
# that died makes anybody wait this long: a living one keeps its step
# locked anyway.
LEASE_SECONDS = 60
# The wait after a failed try: 30 s, 1 min, 2 min ... at most one hour.
FIRST_WAIT_SECONDS = 30
LONGEST_WAIT_SECONDS = 3600
ERROR_LENGTH = 2000
ROWS_PER_INSERT = 1000
# drain(wait=True) asks should_stop at least this often while it waits.
LONGEST_PAUSE_SECONDS = 60

STOPPED = ("the worker stopped during try {tries} of {tries}, before this "
           "step answered")
ENDED_ITSELF = ("the handler ended the transaction itself (commit or "
                "rollback): what it wrote may be stored without the step "
                "being done, so it is not tried again")

_items = JobItem.__table__
_now = func.clock_timestamp(type_=DateTime(timezone=True))
_handlers = {}


class UnknownKind(LookupError):
    """No handler is registered for this kind of job."""


class Later:
    """A handler's answer: not finished, come back after `seconds`.

    What the handler wrote is stored and the step stays pending; the try is
    not counted. `note` (a dict) is kept at the step while it waits, to show
    why.
    """

    def __init__(self, seconds: float, note=None):
        if seconds < 0:
            raise ValueError("a step cannot wait for less than no time")
        self.seconds = seconds
        self.note = dict(note or {})

    def __repr__(self):
        return f"Later({self.seconds}, {self.note})"


def handler(kind):
    """Register the function that does one step of this kind of job."""
    def register(function):
        if _handlers.setdefault(kind, function) is not function:
            raise ValueError(f"two handlers for the job kind {kind!r}")
        return function
    return register


def kinds() -> list:
    """The kinds of jobs this process can do."""
    return sorted(_handlers)


def _handler(kind):
    try:
        return _handlers[kind]
    except KeyError:
        raise UnknownKind(
            f"no handler for the job kind {kind!r}; known: {kinds()}"
        ) from None


def wait_seconds(attempt: int) -> int:
    """How long a step waits after its failed try number `attempt`."""
    return min(LONGEST_WAIT_SECONDS,
               FIRST_WAIT_SECONDS * 2 ** (attempt - 1))


def _is_ready(items):
    return (items.c.status == "pending") & or_(
        items.c.not_before.is_(None), items.c.not_before <= _now)


def enqueue(session: Session, kind, key, steps) -> int:
    """Put steps into a job; the caller commits.

    steps: pairs of (item_key, payload). A step that is already there is
    left exactly as it is - also a finished one - so the same list can be
    put in again after an interruption. Returns how many were new.
    """
    added = 0
    for part in batched(steps, ROWS_PER_INSERT):
        rows = [{"job_kind": kind, "job_key": key, "item_key": item_key,
                 "payload": payload or {}} for item_key, payload in part]
        # RETURNING gives back exactly the rows that went in; a step that
        # was there already is not among them.
        added += len(session.execute(
            insert(_items).values(rows).on_conflict_do_nothing(
                index_elements=["job_kind", "job_key", "item_key"])
            .returning(_items.c.id)).all())
    return added


def progress(session: Session, kind, key) -> dict:
    """How many steps of a job are pending, done and failed."""
    counted = dict(session.execute(
        select(_items.c.status, func.count())
        .where(_items.c.job_kind == kind, _items.c.job_key == key)
        .group_by(_items.c.status)).all())
    result = {status: counted.get(status, 0)
              for status in ("pending", "done", "failed")}
    result["total"] = sum(result.values())
    return result


def waiting(session: Session) -> list:
    """The jobs, as (kind, key), that have a step ready right now.

    Reads every pending step, which is fine for the jobs of today. A job
    of a million steps will want a small table of its own for this.
    """
    return [tuple(row) for row in session.execute(
        select(_items.c.job_kind, _items.c.job_key)
        .where(_is_ready(_items)).distinct()
        .order_by(_items.c.job_kind, _items.c.job_key))]


def _claim(session, kind, key, lease_seconds, max_attempts):
    """Take the next step that is ready.

    Returns (id, number of this try); "failed" when the step was given up
    instead; None when nothing is ready. Stored when this returns.
    """
    other = _items.alias("candidate")
    first_ready = (
        select(other.c.id)
        .where(other.c.job_kind == kind, other.c.job_key == key,
               _is_ready(other))
        .order_by(other.c.id).limit(1)
        # What another worker holds is skipped, not waited for.
        .with_for_update(skip_locked=True).scalar_subquery())
    claimed = session.execute(
        update(_items).where(_items.c.id == first_ready)
        .values(attempts=_items.c.attempts + 1,
                not_before=_now + timedelta(seconds=lease_seconds))
        .returning(_items.c.id, _items.c.attempts)).one_or_none()
    if claimed is None:
        session.rollback()
        return None
    if claimed.attempts > max_attempts:
        # Started max_attempts times and still pending: the last try never
        # answered, or its error would be noted and the step failed.
        session.execute(
            update(_items).where(_items.c.id == claimed.id)
            .values(status="failed", attempts=max_attempts, not_before=None,
                    finished_at=_now, last_error=func.concat_ws(
                        " | ", _items.c.last_error,
                        STOPPED.format(tries=max_attempts))))
        session.commit()
        log.warning("job %s/%s: step %s given up, the worker stopped in "
                    "its last try", kind, key, claimed.id)
        return "failed"
    session.commit()
    return claimed.id, claimed.attempts


def _error_text(error) -> str:
    return f"{type(error).__name__}: {error}"[:ERROR_LENGTH]


def _note_failed_try(session, item, attempt, error, max_attempts) -> str:
    item.last_error = _error_text(error)
    if attempt >= max_attempts:
        item.status, item.not_before, item.finished_at = "failed", None, _now
        outcome = "failed"
    else:
        item.not_before = _now + timedelta(seconds=wait_seconds(attempt))
        outcome = "retry"
    session.commit()
    return outcome


def _stop_for_good(session, item_id, attempt, error) -> str:
    # Whatever the handler left lying in the session is dropped, so that
    # nothing more of it is stored.
    session.rollback()
    session.expunge_all()
    reason = ENDED_ITSELF if error is None else (
        f"{ENDED_ITSELF} | {_error_text(error)}")
    session.execute(
        update(_items)
        .where(_items.c.id == item_id, _items.c.status == "pending",
               _items.c.attempts == attempt)
        .values(status="failed", not_before=None, finished_at=_now,
                last_error=reason[:ERROR_LENGTH]))
    session.commit()
    return "failed"


def work_one(session: Session, kind, key, *, lease_seconds=LEASE_SECONDS,
             max_attempts=MAX_ATTEMPTS):
    """Do one step of a job, and store how it ended.

    Returns "done"; "later" (the handler waits for something outside, its
    writes stored, see Later); "retry" (failed, will be tried again);
    "failed" (given up); "skipped" (somebody else took it in the meantime);
    None when no step is ready. Commits on its own: the session has to be
    free of other work.
    """
    work = _handler(kind)
    claimed = _claim(session, kind, key, lease_seconds, max_attempts)
    if claimed is None or claimed == "failed":
        return claimed
    item_id, attempt = claimed

    # The try number is asked for again: if the lease ran out before we got
    # here and somebody else started the step, it is theirs.
    item = session.scalars(
        select(JobItem)
        .where(JobItem.id == item_id, JobItem.status == "pending",
               JobItem.attempts == attempt)
        .with_for_update().execution_options(populate_existing=True)
    ).one_or_none()
    if item is None:
        session.rollback()
        return "skipped"

    own = session.get_transaction()
    committed = []

    def note_commit(_session):
        committed.append(True)

    raised = None
    waits = False
    event.listen(session, "after_commit", note_commit)
    try:
        # A savepoint: when the handler fails, its writes are taken back
        # and the step itself stays locked, so the error can be noted.
        with session.begin_nested():
            result = work(session, item)
            if session.get_transaction() is own:
                if isinstance(result, Later):
                    # Not done and not failed: the try is given back.
                    waits = True
                    item.attempts = attempt - 1
                    item.not_before = _now + timedelta(seconds=result.seconds)
                    item.result = {"waiting": result.note}
                    item.last_error = None
                else:
                    item.status, item.result = "done", result
                    item.finished_at = _now
                    item.last_error = item.not_before = None
    except Exception as error:
        raised = error
    finally:
        event.remove(session, "after_commit", note_commit)

    if session.get_transaction() is not own:
        if committed or raised is None:
            log.error("job %s/%s: the handler of step %s ended the "
                      "transaction itself", kind, key, item_id)
            return _stop_for_good(session, item_id, attempt, raised)
        # The transaction is gone and nothing was stored: the database
        # went away. Not the step's fault - it is tried again after the
        # lease.
        session.rollback()
        raise raised

    if raised is None:
        session.commit()
        return "later" if waits else "done"
    log.warning("job %s/%s: step %s failed at try %s: %s", kind, key,
                item_id, attempt, _error_text(raised))
    try:
        return _note_failed_try(session, item, attempt, raised, max_attempts)
    except Exception as not_noted:
        # Not even the error could be stored: the database is gone. The
        # step keeps its claim and is tried again after the lease.
        session.rollback()
        raise raised from not_noted


def next_ready_in(session: Session, kind, key):
    """Seconds until a pending step of the job is ready (0: one is ready
    now, or held by another worker); None when no step is pending. Ends the
    transaction it reads in."""
    try:
        seconds = session.scalar(
            select(func.extract("epoch", func.min(func.coalesce(
                _items.c.not_before, _now)) - _now))
            .where(_items.c.job_kind == kind, _items.c.job_key == key,
                   _items.c.status == "pending"))
    finally:
        session.rollback()
    return None if seconds is None else max(0.0, float(seconds))


def drain(session: Session, kind, key, *, seconds=None,
          lease_seconds=LEASE_SECONDS, max_attempts=MAX_ATTEMPTS,
          should_stop=None, wait=False) -> Counter:
    """Do the ready steps of a job one after the other, until none is left,
    the time is up, or should_stop() says so (a source that refuses: the
    steps after it wait for the next start). Returns how many ended how.

    wait: when no step is ready but some wait (Later, or a failed try), wait
    for them within the time - asking should_stop at least once a minute -
    instead of ending. Without seconds that can be hours: a step may wait
    for a mail server that said "try again in four hours"."""
    _handler(kind)
    until = None if seconds is None else time.monotonic() + seconds
    outcomes = Counter()
    while until is None or time.monotonic() < until:
        if should_stop is not None and should_stop():
            break
        outcome = work_one(session, kind, key, lease_seconds=lease_seconds,
                           max_attempts=max_attempts)
        if outcome is None:
            if not wait:
                break
            pause = next_ready_in(session, kind, key)
            if pause is None:
                break
            # A step that is ready but held by another worker: a short
            # pause, not a busy loop.
            pause = max(pause, 1.0)
            if until is not None and time.monotonic() + pause >= until:
                break
            time.sleep(min(pause, LONGEST_PAUSE_SECONDS))
            continue
        outcomes[outcome] += 1
    return outcomes
