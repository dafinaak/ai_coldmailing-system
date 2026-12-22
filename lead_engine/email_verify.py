"""Phase 6, V6, V7 and V8: the checks of the addresses (21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, approved by Dafina on
21.12.2026 (part 6A: built and tested with an invented Reacher). A real
mail server is asked only when two things are true, each checked here:

- LEAD_ENGINE_REACHER_REAL_CHECKS is on (lead_engine/reacher.py refuses
  every real address while it is off) - it goes on only with the server we
  rent (fixed IP, reverse DNS, port 25) and Dafina's word;
- the run has a ceiling, --max-checks, and Dafina's word, every time.

Reacher talks to the mail server of the address without sending mail. One
step is one head (V6):

- the head's addresses are checked one after the other: a check older than
  90 days first (recheck), then the ones not built by us (published,
  Dropcontact), then our guesses, the likeliest first (a guess with
  confidence 0 is never checked);
- the first "valid" ends the head: nothing more is asked about it;
- a domain known to take every address (catch-all, within 90 days) ends it
  too: the address is "catch_all" without being asked (checker "domain");
  when a check finds the domain catch-all, the domain is noted as such;
- an address Instantly saw bounce is never checked again (V8).

How Reacher's answer is read (fields verified in its README, v0.11.11;
the reading is proved at the first real measurement):

    safe                         valid
    risky, smtp.is_catch_all     catch_all
    risky, anything else         risky (full mailbox, disabled mailbox)
    invalid                      invalid
    unknown                      unknown: asked again (V7)

The limits (V7; numbers [supozim], parameters):

- per mail domain: PER_DOMAIN_HOUR checks an hour, PER_DOMAIN_DAY a day;
- per big provider (Microsoft 365, Google, IONOS, Strato):
  PER_PROVIDER_HOUR an hour - their servers see the checks of many firms;
- "try again later" (greylisting, 4xx, no answer in time - Reacher says
  "unknown"): asked again after 15 minutes, 1 hour, 4 hours; after that it
  stays "unknown" - never "invalid";
- Reacher's own ceiling (60 a minute, 10.000 a day) stays as a second net.

The limits are counted in email_check, so a new start keeps them, and two
workers take turns per domain and provider (a lock).

The run stops itself (V7), its steps waiting for the next start, when:

- a named provider answered "unknown" to more than half of at least
  STOP_FEWEST checks within the last hour: the sign that it blocks us;
- Reacher cannot be reached, or the real checks are off;
- --max-checks is reached (all starts of the run together).

An error of Reacher or of the network is never read as "invalid".
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
import hashlib
import json
from typing import Callable, Optional

import requests
from sqlalchemy import text

from lead_engine import (discovery, email_candidates, jobs, mail_provider,
                         merge, reacher)
from lead_engine.models import Base

SOURCE = KIND = "email_verify"
RECHECK = "email_recheck"
FRESH_DAYS = 90
ORIGIN_ORDER = {"published": 0, "dropcontact": 1, "history": 2}
STALE = ("valid", "catch_all", "risky", "unknown")


class VerifyRefused(RuntimeError):
    """The checks cannot run as asked."""


@dataclass(frozen=True)
class Limits:
    per_domain_hour: int = 3
    per_domain_day: int = 10
    per_provider_hour: int = 30
    retry_seconds: tuple = (900, 3600, 14400)
    stop_share: float = 0.5
    stop_fewest: int = 10


_state: dict = {}


def reset() -> None:
    """Before a run: nothing stopped it yet, and the guard's first count
    marks where it begins."""
    _state.clear()
    _state.update(check=reacher.check, loaded=None, max_checks=None,
                  limits=Limits(), stopped=None, since=None)


reset()


def configure(*, check: Optional[Callable] = None, loaded=None,
              max_checks=None, limits: Optional[Limits] = None) -> None:
    """Before a run: how to ask (reacher.check, or an invented one in the
    tests), the most checks the run may make, the limits."""
    reset()
    if check is not None:
        _state["check"] = check
    _state["loaded"] = loaded
    _state["max_checks"] = max_checks
    if limits is not None:
        _state["limits"] = limits


def should_stop() -> bool:
    return _state["stopped"] is not None


def why_stopped() -> Optional[str]:
    return _state["stopped"]


def _stop(reason: str):
    if _state["stopped"] is None:
        _state["stopped"] = reason
    return jobs.Later(0, {"stopped": reason})


# ---------------------------------------------------------- the answer

def outcome_of(raw: dict) -> str:
    """Reacher's answer in our words."""
    reachable = (raw or {}).get("is_reachable")
    if reachable == "safe":
        return "valid"
    if reachable == "invalid":
        return "invalid"
    if reachable == "risky":
        smtp = (raw or {}).get("smtp")
        smtp = smtp if isinstance(smtp, dict) else {}
        return "catch_all" if smtp.get("is_catch_all") else "risky"
    return "unknown"


def _timed_out(error: Exception) -> bool:
    """Reacher took too long - it may have been talking to the server:
    a "try again later", not a broken Reacher."""
    return isinstance(error.__cause__, requests.Timeout) and not isinstance(
        error.__cause__, requests.ConnectTimeout)


# --------------------------------------------------------------- plan

_PERSONS = merge.CHAIN + """
SELECT p.id
FROM person p JOIN chain ch ON ch.firma_uid = p.firma_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
  AND NOT p.left_flag
  AND NOT EXISTS (SELECT 1 FROM email v WHERE v.person_id = p.id
                  AND v.kind = 'personal'
                  AND v.status IN ('valid', 'catch_all')
                  AND v.last_check >= now() - interval '{fresh} days')
  AND EXISTS (SELECT 1 FROM email e WHERE e.person_id = p.id
              AND e.kind = 'personal' AND ({wanted}))
ORDER BY p.id
"""

_UNCHECKED = ("e.status = 'unchecked' AND (e.origin <> 'generated' "
              "OR e.confidence > 0)")
_STALE = ("e.status IN ('valid', 'catch_all', 'risky', 'unknown') AND "
          "e.last_check < now() - interval '{days} days'")

# Phase 9, V7: the addresses about to be used are checked again before the
# 90 days are over - ten days ahead - and only these, not every old one.
BEFORE_USE_DAYS = 80
# A list older than this is no longer about to be used: a new one is made.
WAITING_EXPORT_DAYS = 90

# The heads of the lists that wait: on a sheet that may go out, not
# uploaded to Instantly yet, with an address checked longer ago than the
# days given.
_WAITING = """
SELECT DISTINCT r.person_id
FROM export_row r
JOIN export x ON x.id = r.export_id
JOIN email e ON e.id = r.email_id
WHERE r.person_id IS NOT NULL
  AND r.sheet IN ('send', 'impressum_only')
  AND x.created_at >= now() - CAST(:export_days AS integer) * interval '1 day'
  AND e.status IN ('valid', 'catch_all', 'risky', 'unknown')
  AND e.last_check < now() - CAST(:days AS integer) * interval '1 day'
  AND NOT EXISTS (SELECT 1 FROM instantly_push_row u
                  WHERE u.address = e.address AND u.outcome = 'uploaded')
ORDER BY r.person_id
"""


def waiting_persons(connection, days=BEFORE_USE_DAYS,
                    export_days=WAITING_EXPORT_DAYS) -> list[int]:
    """The heads of the lists that wait for an upload whose address was
    checked more than `days` ago (phase 9, V7)."""
    return list(connection.scalars(text(_WAITING), {
        "days": days, "export_days": export_days}))


_RUNNING = """
SELECT params->>'key' FROM discovery_run
WHERE source = :source AND status = 'running'
  AND left(params->>'key', length(params->>'key') - 13) = :scope
ORDER BY id DESC LIMIT 1
"""


def plan(connection, codes=None, only=None, scope="all",
         recheck=False, persons=None,
         stale_days=FRESH_DAYS) -> discovery.Job:
    """The heads of the ready firms (V1) with an address to check: one not
    checked yet (verify), or one whose check is older than 90 days
    (recheck). A head with a valid or catch-all address checked within 90
    days is done.

    A run of the same scope that was cut off (time, limits, --max-checks)
    goes on: the new start takes its key, so its steps go on where they
    stopped, its checks count towards its --max-checks, and heads that are
    new since join it.

    persons and stale_days (phase 9, V7): only these heads, and a check
    counts as old after stale_days instead of 90 - the addresses of the
    lists that wait, checked again ten days before they would be too old."""
    uids = sorted(email_candidates.ready_firms(connection, codes, only))
    wanted = (_STALE.format(days=int(stale_days)) if recheck
              else _UNCHECKED)
    chosen = None if persons is None else set(persons)
    fresh = int(stale_days) if recheck else FRESH_DAYS
    persons = [person for person in connection.scalars(
        text(_PERSONS.format(wanted=wanted, fresh=fresh)), {"uids": uids})
        if chosen is None or person in chosen]
    numbers = Counter(firms_ready=len(uids), persons=len(persons))
    for row in connection.execute(text(
            "SELECT e.origin, e.status, count(*) AS n FROM email e "
            "WHERE e.person_id = ANY(CAST(:persons AS bigint[])) "
            f"AND e.kind = 'personal' AND ({wanted}) "
            "GROUP BY e.origin, e.status"), {"persons": persons}):
        numbers[f"addresses: {row.origin}, {row.status}"] += row.n
        numbers["addresses"] += row.n
    source = RECHECK if recheck else SOURCE
    extra = {} if chosen is None else {"stale_days": int(stale_days)}
    steps = [(f"person-{person}", {"person": person, **extra})
             for person in persons]
    digest = hashlib.sha1(json.dumps(persons).encode()).hexdigest()[:12]
    params = {"scope": scope, "only": list(only or []), **dict(numbers)}
    if chosen is not None:
        params.update(waiting_lists=True, stale_days=int(stale_days))
    key = connection.scalar(text(_RUNNING), {"source": source,
                                             "scope": scope})
    if key is not None:
        params["goes_on_with"] = key
    return discovery.Job(source, key or f"{scope}-{digest}", steps, params)


# --------------------------------------------------------------- step

_ADDRESSES = """
SELECT e.id, e.address, e.origin, e.status, e.last_check, e.confidence
FROM email e WHERE e.person_id = :person AND e.kind = 'personal'
ORDER BY e.id
"""

_DOMAIN = """
SELECT domain, provider, catch_all, last_probe FROM domain_mail
WHERE domain = :domain
"""

_TRIES = """
SELECT count(*) FROM email_check c
WHERE c.email_id = :id AND c.checker = 'reacher' AND c.temporary
  AND c.checked_at > coalesce((SELECT max(d.checked_at) FROM email_check d
                               WHERE d.email_id = :id AND NOT d.temporary),
                              '-infinity')
"""

_WAITING_UNTIL = """
SELECT max(retry_at) FROM email_check
WHERE email_id = :id AND checker = 'reacher' AND temporary
"""

_LOCK = "SELECT pg_advisory_xact_lock(hashtext(:name))"

_SINCE = """
SELECT count(*) AS n, min(checked_at) AS oldest,
       count(*) FILTER (WHERE outcome = 'unknown') AS unknown
FROM email_check
WHERE checker = 'reacher' AND {column} = :value
  AND checked_at > now() - CAST(:span AS interval)
"""

_CHECK = """
INSERT INTO email_check (email_id, mail_domain, provider, checker, outcome,
                         temporary, retry_at, run_key, raw)
VALUES (:email, :domain, :provider, :checker, :outcome, :temporary,
        :retry_at, :run, CAST(:raw AS jsonb))
"""

_STATUS = """
UPDATE email SET status = :status, last_check = :when, checked_by = :by,
       updated_at = now()
WHERE id = :id AND status <> 'bounced'
"""

_DOMAIN_FOUND = """
INSERT INTO domain_mail AS d (domain, catch_all, last_probe)
VALUES (:domain, :catch_all, :when)
ON CONFLICT (domain) DO UPDATE SET catch_all = EXCLUDED.catch_all,
    last_probe = EXCLUDED.last_probe, updated_at = now()
"""


def queue(rows, now, recheck_first=True, stale_days=FRESH_DAYS) -> list:
    """A head's addresses in the order they are checked (V6). stale_days:
    when a check counts as old (phase 9, V7: 80 for the lists that wait)."""
    stale = sorted((row for row in rows if row.status in STALE
                    and row.last_check is not None
                    and row.last_check < now - timedelta(days=stale_days)),
                   key=lambda row: (STALE.index(row.status), row.last_check,
                                    row.id))
    published = sorted((row for row in rows if row.status == "unchecked"
                        and row.origin != "generated"),
                       key=lambda row: (ORIGIN_ORDER.get(row.origin, 9),
                                        row.id))
    guesses = sorted((row for row in rows if row.status == "unchecked"
                      and row.origin == "generated"
                      and (row.confidence or 0) > 0),
                     key=lambda row: (-(row.confidence or 0), row.id))
    return [*(stale if recheck_first else []), *published, *guesses]


def _seconds_until(connection, moment) -> float:
    return max(0.0, float(connection.scalar(text(
        "SELECT extract(epoch FROM CAST(:at AS timestamptz) - now())"),
        {"at": moment})))


def _counted(connection, column, value, span):
    return connection.execute(text(_SINCE.format(column=column)),
                              {"value": value, "span": span}).one()


def _wait_for_limits(connection, domain, provider, limits: Limits):
    """Seconds to wait before this domain or provider may be asked again;
    0 when it may be asked now."""
    waits = []
    hour = _counted(connection, "mail_domain", domain, "1 hour")
    if hour.n >= limits.per_domain_hour:
        waits.append(("domain_hour", hour.oldest + timedelta(hours=1)))
    day = _counted(connection, "mail_domain", domain, "1 day")
    if day.n >= limits.per_domain_day:
        waits.append(("domain_day", day.oldest + timedelta(days=1)))
    if provider in mail_provider.BIG:
        busy = _counted(connection, "provider", provider, "1 hour")
        if busy.n >= limits.per_provider_hour:
            waits.append(("provider_hour", busy.oldest + timedelta(hours=1)))
    if not waits:
        return 0.0, None
    why, until = max(waits, key=lambda pair: pair[1])
    return _seconds_until(connection, until), why


def _blocks_us(connection, provider, limits: Limits) -> Optional[str]:
    if not provider or provider in ("other", "no MX"):
        return None
    hour = _counted(connection, "provider", provider, "1 hour")
    if hour.n >= limits.stop_fewest and \
            hour.unknown > limits.stop_share * hour.n:
        return (f"{provider} answered 'unknown' to {hour.unknown} of "
                f"{hour.n} checks within the last hour - perhaps it blocks "
                f"us; its checks stop until a person looks")
    return None


def _checks_of_run(connection, run_key) -> int:
    return connection.scalar(text(
        "SELECT count(*) FROM email_check WHERE checker = 'reacher' "
        "AND run_key = :run"), {"run": run_key})


def _write(connection, row, domain, provider, checker, outcome, raw,
           run_key, temporary=False, retry_seconds=None, when=None):
    connection.execute(text(_CHECK), {
        "email": row.id, "domain": domain, "provider": provider,
        "checker": checker, "outcome": outcome, "temporary": temporary,
        "retry_at": (connection.scalar(text(
            "SELECT now() + make_interval(secs => :s)"),
            {"s": retry_seconds}) if temporary else None),
        "run": run_key, "raw": json.dumps(raw, default=str)})
    if not temporary:
        connection.execute(text(_STATUS), {
            "id": row.id, "status": outcome, "by": checker,
            "when": when or connection.scalar(text("SELECT now()"))})


def check_person(connection, person: int, run_key, recheck_first=True,
                 stale_days=FRESH_DAYS):
    """One go at one head: at most one question to a mail server. Returns
    the step's result, or jobs.Later."""
    limits: Limits = _state["limits"]
    now = connection.scalar(text("SELECT now()"))
    rows = connection.execute(text(_ADDRESSES), {"person": person}).all()
    fresh = now - timedelta(days=stale_days)
    for status in ("valid", "catch_all"):
        if any(row.status == status and row.last_check is not None
               and row.last_check >= fresh for row in rows):
            # Found in the meantime: by another run, or the domain.
            return {"persons": 1, f"persons_{status}_already": 1}
    waiting = queue(rows, now, recheck_first, stale_days)
    if not waiting:
        return {"persons": 1, "persons_unresolved": 1}
    row = waiting[0]
    domain = row.address.rpartition("@")[2]
    info = connection.execute(text(_DOMAIN), {"domain": domain}).first()
    provider = info.provider if info is not None else None
    since = email_candidates.catch_all_since(info, now)
    if since is not None:
        _write(connection, row, domain, provider, "domain", "catch_all",
               {"why": "the domain takes every address",
                "domain_checked": since.isoformat()}, run_key, when=since)
        return {"persons": 1, "persons_catch_all": 1}

    # Two workers take turns per provider and per domain.
    if provider in mail_provider.BIG:
        connection.execute(text(_LOCK), {"name": f"email_verify:{provider}"})
    connection.execute(text(_LOCK), {"name": f"email_verify:{domain}"})

    until = connection.scalar(text(_WAITING_UNTIL), {"id": row.id})
    tries = connection.scalar(text(_TRIES), {"id": row.id})
    if tries and until is not None:
        seconds = _seconds_until(connection, until)
        if seconds > 0:
            return jobs.Later(seconds, {"address": row.id,
                                        "why": "asked again later"})
    seconds, why = _wait_for_limits(connection, domain, provider, limits)
    if seconds > 0:
        return jobs.Later(seconds, {"address": row.id, "why": why})
    blocked = _blocks_us(connection, provider, limits)
    if blocked:
        return _stop(blocked)
    if (_state["max_checks"] is not None and run_key is not None
            and _checks_of_run(connection, run_key) >= _state["max_checks"]):
        return _stop(f"--max-checks reached: {_state['max_checks']} checks")

    try:
        answer = _state["check"](row.address, loaded=_state["loaded"])
        raw = answer.get("raw") or {}
        outcome = outcome_of(raw)
    except reacher.Refused as refused:
        return _stop(f"real checks are off: {refused}")
    except reacher.ReacherError as error:
        if not _timed_out(error):
            return _stop(f"Reacher: {error}")
        raw, outcome = {"error": str(error)}, "unknown"

    temporary = outcome == "unknown" and tries < len(limits.retry_seconds)
    retry = limits.retry_seconds[tries] if temporary else None
    _write(connection, row, domain, provider, "reacher", outcome, raw,
           run_key, temporary=temporary, retry_seconds=retry)
    if outcome == "catch_all":
        connection.execute(text(_DOMAIN_FOUND), {"domain": domain,
                                                 "catch_all": True,
                                                 "when": now})
        return {"persons": 1, "persons_catch_all": 1}
    if outcome == "valid":
        if info is not None and info.catch_all:
            # A mailbox told apart from others: the domain no longer takes
            # every address.
            connection.execute(text(_DOMAIN_FOUND), {"domain": domain,
                                                     "catch_all": False,
                                                     "when": now})
        return {"persons": 1, "persons_valid": 1}
    if temporary:
        return jobs.Later(retry, {"address": row.id,
                                  "why": f"unknown, try {tries + 1}"})
    # invalid, risky, or unknown for good: on to the next address.
    return jobs.Later(0, {"address": row.id, "outcome": outcome})


def _step(session, item, recheck_first):
    if should_stop():
        return jobs.Later(0, {"stopped": why_stopped()})
    payload = item.payload
    run_key = f"run-{payload['run_id']}" if "run_id" in payload else None
    return check_person(session.connection(), payload["person"], run_key,
                        recheck_first,
                        payload.get("stale_days", FRESH_DAYS))


@jobs.handler(KIND)
def verify_step(session, item):
    return _step(session, item, recheck_first=False)


@jobs.handler(RECHECK)
def recheck_step(session, item):
    return _step(session, item, recheck_first=True)


# ------------------------------------------------------------- report

def run_numbers(connection, run_id) -> dict:
    """What the checks of one run found, all its starts together."""
    run_key = f"run-{run_id}"
    numbers = Counter()
    for row in connection.execute(text(
            "SELECT checker, outcome, temporary, coalesce(provider, '-') AS "
            "provider, count(*) AS n FROM email_check WHERE run_key = :run "
            "GROUP BY 1, 2, 3, 4"), {"run": run_key}):
        kind = "try_again" if row.temporary else row.outcome
        numbers[f"{row.checker}: {kind}"] += row.n
        numbers[f"{row.checker} at {row.provider}: {kind}"] += row.n
        if row.checker == "reacher":
            numbers["questions_to_mail_servers"] += row.n
    return dict(numbers)


# ------------------------------------------------------------- the guard

def guard(connection) -> dict:
    """What a run of the checks must leave as it is: of the addresses
    everything but their status and its date and checker; the checks there
    were before it began; of domain_mail everything but whether it is
    catch-all and when that was found; every other table but its steps and
    its own runs."""
    if _state["since"] is None:
        _state["since"] = connection.scalar(text("SELECT clock_timestamp()"))
    since = _state["since"].isoformat()
    own = ("email", "email_check", "domain_mail", "job_item",
           "discovery_run")
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in own}

    def columns(table, *left):
        return ", ".join(c.name for c in Base.metadata.tables[table].columns
                         if c.name not in (*left, "updated_at"))

    parts["email"] = (f"(SELECT {columns('email', 'status', 'last_check', 'checked_by')} "
                      f"FROM email)")
    parts["email_check"] = (f"(SELECT * FROM email_check "
                            f"WHERE created_at < '{since}')")
    parts["domain_mail"] = (
        f"(SELECT {columns('domain_mail', 'catch_all', 'last_probe')} "
        f"FROM domain_mail WHERE created_at < '{since}')")
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source NOT IN ('{SOURCE}', "
                              f"'{RECHECK}'))")
    return discovery.checksum(connection, parts)
