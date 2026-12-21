"""Phase 6, V9: Dropcontact as the fallback for the heads the engine left
without an address (21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, approved by Dafina on
21.12.2026 (part 6A). Built, and OFF: every run that pays needs Dafina's
word, with the number of heads and the most credits shown before
(--max-credits; --dry-run shows them and pays nothing).

Who is asked: the heads of the ready firms (V1) the engine tried and could
not resolve - at least one guess checked, none "valid", nothing left to
check, no catch-all or risky address - and with a name and a website that
the engine has not found catch-all within 90 days (Dropcontact would charge
a credit for an address we do not send to).

Nobody is paid for twice (AGENTS.md, 10.09.2026 and 29.09.2026): the old
chain's register (pipeline/dropcontact_register.py) is asked first, as it
is, unchanged -

- found within 90 days: the address is taken over for free, with the day
  and the run of its real check;
- asked within 90 days without a result, or on a domain found catch-all
  within 90 days: nobody is asked;
- else: asked, up to --max-credits heads (an address found costs a credit;
  Dropcontact refunds a head without one).

What is paid for is written where the register reads it, in the form the
zone tool writes (werkzeuge/zona32-dropcontact.py), so the old chain sees
it as well:

    laeufe/leadquellen/lead-engine-dropcontact-<time>/
                                (the register reads "*-dropcontact-*")
        request-id.json         written the moment the batch is paid for,
                                before anything is fetched: a crash costs
                                time, never credits (resume)
        ergebnisse.json         the addresses found
        paid-not-sendable.json  what was paid for and cannot be sent to
                                (catch-all, generic, private): kept
        lead-engine-done.json   the run wrote everything into the database

Into the database: a found address as the head's ("dropcontact", "valid",
the day of the check), a catch-all one as "catch_all" with its domain noted
as catch-all; every answer as a check (email_check, checker
"dropcontact"). An address the engine found "invalid" is not made "valid"
by Dropcontact's answer: the two disagree, and the report shows it.

The client is the old chain's (pipeline/sources/dropcontact.py), used as it
is.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime
import json
from pathlib import Path
from typing import Optional

from sqlalchemy import text

from lead_engine import discovery, email_candidates, merge
from lead_engine.models import Base
from pipeline.dropcontact_register import load_register, person_key
from pipeline.dropcontact_rounds import is_catch_all, paid_unusable

SOURCE = "email_dropcontact"
FOLDER = "lead-engine-dropcontact"
DONE = "lead-engine-done.json"
USABLE = "nominative@pro"


class FallbackRefused(RuntimeError):
    """The fallback cannot run as asked."""


_UNRESOLVED = merge.CHAIN + """
SELECT p.id AS person_id, p.firma_uid, p.first_name, p.last_name,
       ch.primary_uid, pc.domain AS website,
       coalesce(pc.legal_name, pc.trading_name, '') AS company
FROM person p
JOIN chain ch ON ch.firma_uid = p.firma_uid
JOIN company pc ON pc.firma_uid = ch.primary_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
  AND NOT p.left_flag
  AND pc.domain IS NOT NULL
  AND coalesce(btrim(p.first_name), '') <> ''
  AND coalesce(btrim(p.last_name), '') <> ''
  AND NOT EXISTS (SELECT 1 FROM email e WHERE e.person_id = p.id
                  AND e.status IN ('valid', 'catch_all', 'risky'))
  AND NOT EXISTS (SELECT 1 FROM email e WHERE e.person_id = p.id
                  AND e.status = 'unchecked'
                  AND (e.origin <> 'generated' OR e.confidence > 0))
  AND EXISTS (SELECT 1 FROM email e WHERE e.person_id = p.id
              AND e.origin = 'generated'
              AND e.status IN ('invalid', 'unknown'))
  AND NOT EXISTS (SELECT 1 FROM domain_mail d WHERE d.domain = pc.domain
                  AND d.catch_all
                  AND d.last_probe >= now() - interval '90 days')
ORDER BY ch.primary_uid, p.id
"""


def unresolved(connection, codes=None, only=None) -> list[dict]:
    uids = sorted(email_candidates.ready_firms(connection, codes, only))
    return [row._asdict() for row in connection.execute(
        text(_UNRESOLVED), {"uids": uids})]


def split(persons, register, today) -> tuple[list, list, list]:
    """(taken over for free, not asked, to ask) by the register's rules.
    The same person twice (the same name at the same website: two rows of
    merged firms) is asked once; the second waits for the register."""
    reuse, skip, ask, asked = [], [], [], set()
    for person in persons:
        known, mail = register.reuse(person["first_name"],
                                     person["last_name"], person["website"],
                                     today=today)
        key = person_key(person["first_name"], person["last_name"],
                         person["website"])
        if known and mail:
            reuse.append({**person, **mail})
        elif known or key in asked:
            skip.append(person)
        else:
            asked.add(key)
            ask.append(person)
    return reuse, skip, ask


def leadquellen(project_dir) -> Path:
    return Path(project_dir) / "laeufe" / "leadquellen"


def unfinished(project_dir) -> list[Path]:
    """Folders of this fallback that were paid for and not finished."""
    return sorted(folder for folder in leadquellen(project_dir).glob(
        f"{FOLDER}-*") if (folder / "request-id.json").exists()
        and not (folder / DONE).exists())


def plan(connection, project_dir, codes=None, only=None, today=None,
         max_credits=None) -> dict:
    persons = unresolved(connection, codes, only)
    register = load_register(project_dir)
    reuse, skip, ask = split(persons, register, today or date.today())
    limit = len(ask) if max_credits is None else max(0, int(max_credits))
    return {"persons": persons, "reuse": reuse, "skip": skip,
            "ask": ask[:limit], "waiting": ask[limit:],
            "unfinished": [str(f) for f in unfinished(project_dir)]}


def _write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1,
                               default=str), encoding="utf-8")


def _request(person) -> dict:
    return {"first_name": person["first_name"],
            "last_name": person["last_name"],
            "company": person.get("company") or "",
            "website": person["website"]}


def pay(client, folder: Path, ask) -> list:
    """Hand the batch over - paid from here on - write its request at once,
    then fetch it. Returns [(person, raw row or None, time)]."""
    requests_ = [_request(person) for person in ask]
    request_id, sent = client.batch_abgeben(requests_)
    if request_id is None:
        return []
    zeit = datetime.now().isoformat(timespec="seconds")
    _write_json(folder / "request-id.json", {
        "request_id": request_id,
        "gesendet_nr": [nr for nr, _ in sent],
        "gesendet": [{"first_name": ask[nr]["first_name"],
                      "last_name": ask[nr]["last_name"],
                      "website": ask[nr]["website"],
                      "person_id": ask[nr]["person_id"],
                      "firma_uid": ask[nr]["firma_uid"],
                      "company": ask[nr].get("company") or ""}
                     for nr, _ in sent],
        "zeit": zeit, "credits_left": getattr(client, "credits_left", None)})
    return fetch(client, folder)


def fetch(client, folder: Path) -> list:
    """Fetch a batch that was paid for (free, also again after a crash),
    each row checked against the name that was sent."""
    stored = json.loads((folder / "request-id.json").read_text(
        encoding="utf-8"))
    sent = stored["gesendet"]
    client.batch_abholen(stored["request_id"],
                         list(enumerate(sent)), len(sent))
    rows = list(getattr(client, "letzte_zeilen", None) or [])
    if len(rows) != len(sent):
        raise FallbackRefused(
            f"{folder.name}: {len(rows)} rows for {len(sent)} heads sent - "
            f"which row is whose is not sure; nothing written")
    return [(person, row, stored.get("zeit")) for person, row in
            zip(sent, rows)]


def _found(row) -> Optional[dict]:
    for entry in (row or {}).get("email") or []:
        if entry.get("qualification") == USABLE and entry.get("email"):
            return entry
    return None


def files(folder: Path, answered) -> dict:
    """ergebnisse.json and paid-not-sendable.json, in the zone tool's
    form."""
    found, numbers = [], Counter()
    for person, row, _ in answered:
        mail = _found(row)
        if mail is None:
            continue
        numbers["found"] += 1
        found.append({
            "name": person.get("company") or "", "domain": person["website"],
            "website": person["website"],
            "dropcontact": {k: v for k, v in (row or {}).items()
                            if k not in ("email", "first_name", "last_name",
                                         "full_name")},
            "leads": [{"first_name": person["first_name"],
                       "last_name": person["last_name"],
                       "email": mail["email"], "source": "dropcontact",
                       "notizen": []}]})
    unusable = paid_unusable([p for p, _, _ in answered],
                             [r for _, r, _ in answered])
    zeit = answered[0][2] if answered else None
    for entry in unusable:
        entry["zeit"] = zeit
    numbers["paid_not_sendable"] = len(unusable)
    _write_json(folder / "ergebnisse.json", found)
    _write_json(folder / "paid-not-sendable.json", unusable)
    return dict(numbers)


_INSERT = """
INSERT INTO email (address, person_id, firma_uid, kind, origin, method,
                   status, checked_by, last_check)
VALUES (:address, :person, :uid, 'personal', 'dropcontact', :method,
        :status, 'dropcontact', :when)
ON CONFLICT (address) DO NOTHING RETURNING id
"""

_EXISTING = "SELECT id, person_id, status FROM email WHERE address = :address"

_MADE_VALID = """
UPDATE email SET status = :status, checked_by = 'dropcontact',
       last_check = :when, updated_at = now()
WHERE id = :id
"""

_CHECK = """
INSERT INTO email_check (email_id, mail_domain, provider, checker, outcome,
                         checked_at, run_key, raw)
VALUES (:email, :domain,
        (SELECT provider FROM domain_mail WHERE domain = :domain),
        'dropcontact', :outcome, :when, :run, CAST(:raw AS jsonb))
"""

_CATCH_ALL = """
INSERT INTO domain_mail AS d (domain, catch_all, last_probe)
VALUES (:domain, true, :when)
ON CONFLICT (domain) DO UPDATE SET catch_all = true,
    last_probe = greatest(d.last_probe, EXCLUDED.last_probe),
    updated_at = now()
"""


def _store_one(connection, person, address, outcome, method, when, raw,
               run_key, numbers) -> None:
    address = address.strip().lower()
    domain = address.rpartition("@")[2]
    new_id = connection.scalar(text(_INSERT), {
        "address": address, "person": person["person_id"],
        "uid": person["firma_uid"], "method": method, "status": outcome,
        "when": when})
    if new_id is None:
        existing = connection.execute(text(_EXISTING),
                                      {"address": address}).one()
        if existing.person_id != person["person_id"]:
            numbers["taken_by_another_row"] += 1
            return
        new_id = existing.id
        if existing.status in ("invalid", "bounced"):
            # The engine (or a send) says otherwise: the address is left
            # as it is; Dropcontact's answer is kept among its checks.
            numbers[f"disagrees_with_{existing.status}"] += 1
        else:
            connection.execute(text(_MADE_VALID), {"id": existing.id,
                                                   "status": outcome,
                                                   "when": when})
            numbers[f"{outcome}_on_a_known_address"] += 1
    else:
        numbers[f"{outcome}_new"] += 1
    connection.execute(text(_CHECK), {
        "email": new_id, "domain": domain, "outcome": outcome, "when": when,
        "run": run_key, "raw": json.dumps(raw, default=str)})
    if outcome == "catch_all":
        connection.execute(text(_CATCH_ALL), {"domain": domain,
                                              "when": when})


def store(connection, reused, answered, run_key) -> dict:
    """Write the answers into the database, in one transaction."""
    numbers = Counter()
    for person in reused:
        when = datetime.fromisoformat(person["reused_date"])
        _store_one(connection, person, person["email"], "valid",
                   person.get("qualification") or USABLE, when,
                   {"reused_from": person["reused_from"],
                    "date": person["reused_date"]}, run_key, numbers)
    now = connection.scalar(text("SELECT now()"))
    for person, row, _ in answered:
        mail = _found(row)
        if mail is not None:
            _store_one(connection, person, mail["email"], "valid",
                       mail["qualification"], now,
                       {"qualification": mail["qualification"]}, run_key,
                       numbers)
            continue
        caught = next((entry for entry in (row or {}).get("email") or []
                       if entry.get("email")
                       and is_catch_all(entry.get("qualification"))), None)
        if caught is not None:
            _store_one(connection, person, caught["email"], "catch_all",
                       caught["qualification"], now,
                       {"qualification": caught["qualification"]}, run_key,
                       numbers)
        else:
            numbers["no_usable_answer"] += 1
    return dict(numbers)


def finish(folder: Path, numbers) -> None:
    _write_json(folder / DONE, {"finished": datetime.now().isoformat(
        timespec="seconds"), "numbers": numbers})


def new_folder(project_dir, now=None) -> Path:
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    folder = leadquellen(project_dir) / f"{FOLDER}-{stamp}"
    folder.mkdir(parents=True, exist_ok=False)
    return folder


# ------------------------------------------------------------- a run

def numbers_of(planned) -> dict:
    return {"persons_unresolved": len(planned["persons"]),
            "taken_over_free": len(planned["reuse"]),
            "not_asked_known": len(planned["skip"]),
            "to_ask": len(planned["ask"]),
            "credits_at_most": len(planned["ask"]),
            "left_for_later": len(planned["waiting"]),
            "unfinished_batches": len(planned["unfinished"])}


def _paid_batch(engine, client, folder: Path, answered) -> dict:
    """What a paid batch found: into its folder, then into the database;
    the folder is finished only when both hold it."""
    numbers = files(folder, answered)
    with engine.begin() as connection:
        numbers.update(store(connection, [], answered,
                             f"dropcontact-{folder.name}"))
    finish(folder, numbers)
    return numbers


def go(engine, project_dir, client, *, make_backup, max_credits, codes=None,
       only=None, today=None, now=None) -> dict:
    """One run of the fallback. A batch paid for and not finished (a crash,
    a slow answer) is fetched again first, for free, and nothing new is paid
    for in that run. Else the register's addresses are taken over, and at
    most max_credits heads are asked."""
    if max_credits is None or int(max_credits) < 0:
        raise FallbackRefused("--max-credits is needed: the most heads "
                              "Dropcontact may be asked about in this run")
    reset()
    report = {"source": SOURCE, "backup": make_backup()}
    with engine.begin() as connection:
        before = guard(connection)
    folders = unfinished(project_dir)
    if folders:
        report["fetched_again"] = {
            folder.name: _paid_batch(engine, client, folder,
                                     fetch(client, folder))
            for folder in folders}
        report["note"] = ("batches paid for earlier were fetched again, "
                          "free; nothing new was paid for")
    else:
        with engine.begin() as connection:
            planned = plan(connection, project_dir, codes, only, today,
                           max_credits)
        report["planned"] = numbers_of(planned)
        if planned["reuse"]:
            with engine.begin() as connection:
                report["taken_over"] = store(connection, planned["reuse"],
                                             [], "dropcontact-register")
        if planned["ask"]:
            folder = new_folder(project_dir, now)
            report["folder"] = str(folder)
            report["paid"] = _paid_batch(engine, client, folder,
                                         pay(client, folder, planned["ask"]))
            report["credits_left"] = getattr(client, "credits_left", None)
    with engine.begin() as connection:
        report["others_unchanged"] = guard(connection) == before
    report["status"] = "done" if report["others_unchanged"] else "failed"
    return report


# ------------------------------------------------------------- the guard

_state = {"since": None}


def reset() -> None:
    _state["since"] = None


def guard(connection) -> dict:
    """What the fallback must leave as it is: of the addresses there before
    it, everything but the status and its date and checker; the checks there
    before it; of domain_mail everything but whether it is catch-all and
    since when; every other table."""
    if _state["since"] is None:
        _state["since"] = connection.scalar(text("SELECT clock_timestamp()"))
    since = _state["since"].isoformat()
    own = ("email", "email_check", "domain_mail")
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in own}

    def columns(table, *left):
        return ", ".join(c.name for c in Base.metadata.tables[table].columns
                         if c.name not in (*left, "updated_at"))

    parts["email"] = (f"(SELECT {columns('email', 'status', 'last_check', 'checked_by')} "
                      f"FROM email WHERE created_at < '{since}')")
    parts["email_check"] = (f"(SELECT * FROM email_check "
                            f"WHERE created_at < '{since}')")
    parts["domain_mail"] = (
        f"(SELECT {columns('domain_mail', 'catch_all', 'last_probe')} "
        f"FROM domain_mail WHERE created_at < '{since}')")
    return discovery.checksum(connection, parts)
