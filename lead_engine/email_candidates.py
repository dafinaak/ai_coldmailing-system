"""Phase 6, V1, V2, V4, V5 and V8: the addresses we build for the heads of
the firms that are ready for a campaign but have no address (21.12.2026).

Plan: docs/lead-engine-faza6-plan-2026-12-21.md, approved by Dafina on
21.12.2026 (part 6A). Nothing is asked here - no mail server, no DNS: the
guesses are written as "unchecked", and an unchecked guess never goes into a
list for sending (lead_engine/email_verify.py checks them).

Who (V1): the heads of an active firm, with the firms merged into it,

- that is "yes" for an industry profile (--only: these) in its current
  version, and "yes" for the automation check ("not an automation
  provider") with no "no" beside it;
- that is not blocked (suppression_list: the firm, or one of its domains);
- in the zone, when one is asked for.

A head with no first name or last name, one who has left, or one the merged
firms hold twice (the same name) gets no guesses. Nor does a head who has an
address: valid, catch-all or risky, or one not built by us that waits for
its check (published, Dropcontact). Prokurists are never stored at all.

Where (V2): the domain the firm's mail lives on, in this order:

1. the domain of its personal addresses we know (not our own guesses,
   unless a check confirmed one);
2. the domain of its published firm addresses (info@ ...), when it is not
   the website's;
3. the domain of its website.

Free mail (gmail.com, t-online.de ...) never; a domain only with a mail
server (MX, lead_engine/mail_dns.py). A domain DNS was not asked about yet
stops the firm: run "mx" first.

What (V4, V5): up to MAX_CANDIDATES guesses a head, from the formats
learned (lead_engine/email_learn.py), as rows of email: origin "generated",
status "unchecked", method the format and where it was learned, confidence
how likely the guess is. Left out: a guess that reads like a firm's mailbox
(it@, hr@), a guess another head of the firm could get as well (two Thomas
- thomas@ is nobody's), a blocked address, and an address the database
has already (counted).

Catch-all (V8): on a domain known to take every address, checked within 90
days, a head gets only the likeliest guess, stored as "catch_all" at once,
with the day of the domain's check - the address itself is not asked
(email_check: checker "domain"). It is kept apart and never "valid".

--again ranks again the unchecked guesses of the heads who have some, with
what is learned now: a guess that is no longer among the best keeps its row
with confidence 0 and is never checked; checked guesses stay as they are and
count towards the most a head gets.

After a bounce (phase 8, V9; 22.12.2026): the address that bounced stays
bad and is never guessed again. A head with such an address gets, and keeps,
only guesses in a format proven on the mail domain - by a mail delivered
there, or by an address Dropcontact confirmed. Without such proof the head
gets no next guess, and its unchecked ones are kept with confidence 0, never
checked. The domain itself is not blocked.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import hashlib
from itertools import batched
import json
from typing import Optional

from sqlalchemy import text

from lead_engine import (classify, discovery, email_learn, jobs,
                         mail_provider, merge, profiles)
from lead_engine.models import Base

SOURCE = KIND = "email_candidates"
STEP = 100                   # firms per step
MAX_CANDIDATES = 5           # V4: within 5 guesses 78.8-87.3 % (phase 0)
# Phase 8, V9: what proves a format on a domain after a bounce there.
PROOF = ("delivered", "dropcontact")
FRESH_DAYS = 90
_LOCK = ("SELECT pg_advisory_xact_lock("
         "hashtext('lead_engine.email_candidates'))")

# Statuses of an address that make its head no target for guesses: it is
# confirmed, or known as catch-all or risky (it exists).
HAS_ADDRESS = ("valid", "catch_all", "risky")


class CandidatesRefused(RuntimeError):
    """The guesses cannot be built as asked."""


# ---------------------------------------------------------------- who

_RESULTS = merge.CHAIN + """
SELECT ch.primary_uid, r.profile, r.profile_version, r.result
FROM profile_result r JOIN chain ch ON ch.firma_uid = r.firma_uid
WHERE r.profile = ANY(CAST(:keys AS text[]))
"""

_BLOCKED = merge.CHAIN + """
SELECT DISTINCT ch.primary_uid FROM chain ch
JOIN company c ON c.firma_uid = ch.firma_uid
WHERE EXISTS (SELECT 1 FROM suppression_list s
              WHERE s.kind = 'company' AND s.value = c.firma_uid)
   OR (c.domain IS NOT NULL AND EXISTS (
          SELECT 1 FROM suppression_list s
          WHERE s.kind = 'domain' AND s.value = c.domain))
"""


def ready_firms(connection, codes=None, only=None) -> set[str]:
    """V1: the active firms ready for a campaign but for the address."""
    ready = industry_ready(connection, only)
    if codes is not None:
        ready &= classify.in_zone(connection, codes)
    blocked = set(connection.scalars(text(_BLOCKED)))
    return ready - blocked


def industry_ready(connection, only=None) -> set[str]:
    """The active firms whose industry profile says "yes" in its current
    version and that do not sell automation themselves - before the region
    and the blocklists. The one rule for "ready" of phases 6 and 7."""
    current = profiles.current(connection)
    if not current:
        raise CandidatesRefused(
            "the database has no profiles: write them first with "
            "werkzeuge/lead-engine-companies.py profiles")
    keys = [k for k in (only or profiles.INDUSTRY) if k in current]
    automation = current.get(profiles.AUTOMATION)
    if not keys or automation is None:
        return set()
    found = defaultdict(lambda: defaultdict(set))
    for row in connection.execute(text(_RESULTS),
                                  {"keys": [*keys, profiles.AUTOMATION]}):
        found[row.primary_uid][(row.profile, row.profile_version)].add(
            row.result)
    ready = set()
    for uid, results in found.items():
        industry = any("yes" in results.get((k, current[k].version), ())
                       for k in keys)
        checked = results.get((profiles.AUTOMATION, automation.version),
                              set())
        if industry and "yes" in checked and "no" not in checked:
            ready.add(uid)
    return ready


# ------------------------------------------------------- what we know

_COMPANIES = merge.CHAIN + """
SELECT ch.primary_uid, c.firma_uid, c.domain
FROM chain ch JOIN company c ON c.firma_uid = ch.firma_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
ORDER BY ch.primary_uid, c.firma_uid <> ch.primary_uid, c.firma_uid
"""

_HEADS = merge.CHAIN + """
SELECT ch.primary_uid, p.id, p.firma_uid, p.name_key, p.first_name,
       p.last_name, p.left_flag
FROM person p JOIN chain ch ON ch.firma_uid = p.firma_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
ORDER BY ch.primary_uid, p.firma_uid <> ch.primary_uid, p.id
"""

_EMAILS = merge.CHAIN + """
SELECT ch.primary_uid, e.id, e.address, e.person_id, e.kind, e.origin,
       e.status, e.last_check, e.confidence, e.method
FROM email e JOIN chain ch ON ch.firma_uid = e.firma_uid
WHERE ch.primary_uid = ANY(CAST(:uids AS text[]))
ORDER BY e.id
"""

_DOMAINS = """
SELECT domain, mx_host, provider, mx_checked_at, catch_all, last_probe
FROM domain_mail WHERE domain = ANY(CAST(:domains AS text[]))
"""


@dataclass
class Firm:
    uid: str
    websites: list = field(default_factory=list)
    heads: list = field(default_factory=list)
    emails: list = field(default_factory=list)


def firms_of(connection, uids) -> dict[str, Firm]:
    listed = sorted(uids)
    firms = {uid: Firm(uid) for uid in listed}
    for row in connection.execute(text(_COMPANIES), {"uids": listed}):
        if row.domain and row.domain not in firms[row.primary_uid].websites:
            firms[row.primary_uid].websites.append(row.domain)
    for row in connection.execute(text(_HEADS), {"uids": listed}):
        firms[row.primary_uid].heads.append(row)
    for row in connection.execute(text(_EMAILS), {"uids": listed}):
        firms[row.primary_uid].emails.append(row)
    return firms


def domains_known(connection, domains) -> dict:
    return {row.domain: row for row in connection.execute(
        text(_DOMAINS), {"domains": sorted(set(domains))})}


def _counted_order(counter: Counter) -> list[str]:
    return [d for d, _ in sorted(counter.items(), key=lambda p: (-p[1], p[0]))]


def mail_domain_options(firm: Firm) -> list[tuple[str, str]]:
    """V2: (domain, why) in the order they are tried, without free mail
    and without repeats."""
    personal, generic = Counter(), Counter()
    for row in firm.emails:
        domain = email_learn.domain_of(row.address)
        if row.kind == "personal":
            if row.status in ("invalid", "bounced"):
                continue
            if row.origin == "generated" and row.status != "valid":
                continue
            personal[domain] += 1
        elif row.kind == "generic" and domain not in firm.websites:
            generic[domain] += 1
    options, seen = [], set()
    for why, domains in (("personal", _counted_order(personal)),
                         ("generic", _counted_order(generic)),
                         ("website", firm.websites)):
        for domain in domains:
            if domain in seen or mail_provider.is_free_mail(domain):
                continue
            seen.add(domain)
            options.append((domain, why))
    return options


def choose_mail_domain(options, known: dict) -> tuple[Optional[str], str]:
    """The first option with a mail server; (None, why not) else."""
    for domain, why in options:
        info = known.get(domain)
        if info is None or info.mx_checked_at is None:
            return None, "mx_not_looked_up"
        if info.mx_host:
            return domain, why
    return None, "no_mail_server" if options else "no_domain"


def catch_all_since(info, now) -> Optional[datetime]:
    """The day the domain was found catch-all, when that is within 90
    days; else None."""
    if (info is None or not info.catch_all or info.last_probe is None
            or info.last_probe < now - timedelta(days=FRESH_DAYS)):
        return None
    return info.last_probe


def heads_of(firm: Firm) -> tuple[list, Counter]:
    """The heads that may get guesses, one row per name; and the numbers of
    those left out."""
    numbers, seen, kept = Counter(), set(), []
    for head in firm.heads:
        if head.name_key in seen:
            numbers["persons_twice_in_merged_firms"] += 1
            continue
        seen.add(head.name_key)
        kept.append(head)
    return kept, numbers


def has_address(rows) -> bool:
    """A head's own addresses: one confirmed or known, or one not built by
    us that waits for its check."""
    return any(row.status in HAS_ADDRESS
               or (row.status == "unchecked" and row.origin != "generated")
               for row in rows)


def mx_domains(connection, codes=None, only=None) -> list[str]:
    """Every domain the guesses of these firms may be built on, and every
    domain with evidence: the ones "mx" asks DNS about."""
    firms = firms_of(connection, ready_firms(connection, codes, only))
    domains = {domain for firm in firms.values()
               for domain, _ in mail_domain_options(firm)}
    found, _ = email_learn.evidence(connection)
    domains |= {item.domain for item in found}
    return sorted(domains)


# --------------------------------------------------------------- plan

def plan(connection, codes=None, only=None, scope="all",
         max_candidates=MAX_CANDIDATES, again=False) -> discovery.Job:
    if max_candidates < 1:
        raise CandidatesRefused("a head gets at least one guess")
    uids = sorted(ready_firms(connection, codes, only))
    found, numbers = email_learn.evidence(connection)
    base = email_learn.overall(found)
    shared = {email_learn.key(fmt): share for fmt, share in base.items()}
    payload = {"overall": shared, "max": max_candidates, "again": again}
    steps = [(f"firms-{number:05d}", {"firms": list(part), **payload})
             for number, part in enumerate(batched(uids, STEP), 1)]
    digest = hashlib.sha1(json.dumps([uids, payload], sort_keys=True)
                          .encode()).hexdigest()[:12]
    params = {"scope": scope, "only": list(only or profiles.INDUSTRY),
              "firms_ready": len(uids), "max_candidates": max_candidates,
              "again": again,
              **{f"evidence: {name}": n for name, n in numbers.items()},
              "overall_order": [{"format": email_learn.key(fmt),
                                 "share": round(base[fmt], 4)}
                                for fmt in email_learn.order(base)[:8]]}
    return discovery.Job(SOURCE, f"{scope}-{digest}", steps, params)


# --------------------------------------------------------------- step

_INSERT = """
INSERT INTO email (address, person_id, firma_uid, kind, origin, method,
                   confidence, status, checked_by, last_check)
VALUES (:address, :person, :uid, 'personal', 'generated', :method,
        :confidence, :status, :checked_by, :last_check)
ON CONFLICT (address) DO NOTHING RETURNING id
"""

_DOMAIN_CHECK = """
INSERT INTO email_check (email_id, mail_domain, provider, checker, outcome,
                         checked_at, run_key, raw)
VALUES (:email, :domain, :provider, 'domain', 'catch_all', :when, :run,
        CAST(:raw AS jsonb))
"""

_RERANK = """
UPDATE email SET confidence = :confidence, method = :method,
       updated_at = now()
WHERE id = :id AND status = 'unchecked' AND origin = 'generated'
  AND (confidence IS DISTINCT FROM :confidence
       OR method IS DISTINCT FROM :method)
"""


def _blocked_addresses(connection, addresses) -> set[str]:
    return set(connection.scalars(text(
        "SELECT value FROM suppression_list WHERE kind = 'email' "
        "AND value = ANY(CAST(:values AS text[]))"),
        {"values": sorted(addresses)}))


def _taken(connection, addresses) -> dict:
    return dict(connection.execute(text(
        "SELECT address, person_id FROM email "
        "WHERE address = ANY(CAST(:values AS text[]))"),
        {"values": sorted(addresses)}).all())


def _blocked_domains(connection, domains) -> set[str]:
    return set(connection.scalars(text(
        "SELECT value FROM suppression_list WHERE kind = 'domain' "
        "AND value = ANY(CAST(:values AS text[]))"),
        {"values": sorted(domains)}))


def firm_step(connection, firm: Firm, known: dict, domain_counts: dict,
              base: dict, limit: int, again: bool, run_key, now,
              blocked_domains, proven=None) -> Counter:
    """The guesses of one firm's heads. proven: domain: the formats proven
    there (PROOF) - after a bounce only these are guessed (V9)."""
    numbers = Counter(firms=1)
    domain, why = choose_mail_domain(mail_domain_options(firm), known)
    if domain is None:
        numbers[f"firms_{why}"] += 1
        return numbers
    if domain in blocked_domains:
        numbers["firms_mail_domain_blocked"] += 1
        return numbers
    numbers[f"mail_domain_from_{why}"] += 1
    info = known[domain]
    counts = domain_counts.get(domain, Counter())
    probabilities = email_learn.domain_probabilities(counts, base)
    catch_all = catch_all_since(info, now)
    numbers["firms_catch_all" if catch_all else "firms_with_mail_domain"] += 1
    heads, left_out = heads_of(firm)
    numbers.update(left_out)
    own = defaultdict(list)
    for row in firm.emails:
        if row.person_id is not None:
            own[row.person_id].append(row)
    named = [head for head in heads
             if email_learn.clean_name(head.first_name)
             and email_learn.clean_name(head.last_name)]
    possible = {head.id: email_learn.every_local(
        head.first_name, head.last_name, probabilities) for head in named}
    for head in heads:
        numbers["persons"] += 1
        if head.left_flag:
            numbers["persons_left"] += 1
            continue
        if head.id not in possible:
            numbers["persons_without_name"] += 1
            continue
        rows = own[head.id]
        if has_address(rows):
            numbers["persons_with_address"] += 1
            continue
        generated = [row for row in rows if row.origin == "generated"]
        bounced = any(row.status == "bounced" for row in rows)
        if bounced:
            numbers["persons_after_a_bounce"] += 1
        if generated and not again and not bounced:
            numbers["persons_with_guesses"] += 1
            continue
        if catch_all and any(row.status == "catch_all" for row in generated):
            numbers["persons_with_guesses"] += 1
            continue
        others = set().union(*(possible[other] for other in possible
                               if other != head.id))
        ranked = email_learn.guesses(head.first_name, head.last_name,
                                     probabilities, counts)
        kept = []
        for guess in ranked:
            if guess.local in others:
                numbers["guesses_shared_with_another_head"] += 1
                continue
            if bounced and guess.fmt not in (proven or {}).get(domain, ()):
                numbers["guesses_not_proven_after_a_bounce"] += 1
                continue
            kept.append(guess)
        checked = {row.address for row in generated
                   if row.status != "unchecked"}
        slots = (1 if catch_all else limit) - len(checked)
        wanted = [g for g in kept
                  if f"{g.local}@{domain}" not in checked][:max(slots, 0)]
        addresses = {f"{g.local}@{domain}" for g in wanted}
        blocked = _blocked_addresses(connection, addresses) if addresses \
            else set()
        taken = _taken(connection, addresses) if addresses else {}
        mine = {row.address: row for row in generated
                if row.status == "unchecked"}
        added = 0
        for guess in wanted:
            address = f"{guess.local}@{domain}"
            if address in blocked:
                numbers["guesses_blocked"] += 1
                continue
            if address in mine:
                numbers["guesses_ranked_again"] += connection.execute(
                    text(_RERANK), {"id": mine.pop(address).id,
                                    "confidence": guess.probability,
                                    "method": email_learn.method(guess)}
                ).rowcount
                continue
            if address in taken:
                numbers["guesses_taken_by_another_row"] += 1
                continue
            new_id = connection.scalar(text(_INSERT), {
                "address": address, "person": head.id,
                "uid": head.firma_uid, "method": email_learn.method(guess),
                "confidence": guess.probability,
                "status": "catch_all" if catch_all else "unchecked",
                "checked_by": "domain" if catch_all else None,
                "last_check": catch_all})
            if new_id is None:
                numbers["guesses_taken_by_another_row"] += 1
                continue
            added += 1
            if catch_all:
                connection.execute(text(_DOMAIN_CHECK), {
                    "email": new_id, "domain": domain,
                    "provider": info.provider, "when": catch_all,
                    "run": run_key, "raw": json.dumps({
                        "why": "the domain takes every address",
                        "domain_checked": catch_all.isoformat()})})
                numbers["guesses_catch_all"] += 1
            else:
                numbers["guesses_added"] += 1
        for row in mine.values():
            # No longer among the best: kept, never checked.
            numbers["guesses_retired"] += connection.execute(
                text(_RERANK), {"id": row.id, "confidence": 0.0,
                                "method": row.method}).rowcount
        numbers["persons_given_guesses" if added else
                "persons_without_new_guess"] += 1
    return numbers


@jobs.handler(KIND)
def candidates_step(session, item) -> dict:
    connection = session.connection()
    connection.execute(text(_LOCK))
    payload = item.payload
    base = {email_learn.fmt_of(stored): share
            for stored, share in payload["overall"].items()}
    firms = firms_of(connection, payload["firms"])
    options = {uid: mail_domain_options(firm) for uid, firm in firms.items()}
    known = domains_known(connection, {domain for found in options.values()
                                       for domain, _ in found})
    chosen = {choose_mail_domain(found, known)[0]
              for found in options.values()} - {None}
    found, _ = email_learn.evidence(connection, chosen)
    domain_counts = defaultdict(Counter)
    proven = defaultdict(set)
    for piece in found:
        if piece.fmt:
            domain_counts[piece.domain][piece.fmt] += 1
            if piece.source in PROOF:
                proven[piece.domain].add(piece.fmt)
    now = connection.scalar(text("SELECT now()"))
    blocked_domains = _blocked_domains(connection, chosen) if chosen \
        else set()
    run_key = f"run-{payload['run_id']}" if "run_id" in payload else None
    numbers = Counter()
    for uid in payload["firms"]:
        numbers.update(firm_step(connection, firms[uid], known,
                                 domain_counts, base, payload["max"],
                                 payload["again"], run_key, now,
                                 blocked_domains, proven))
    return dict(numbers)


# ------------------------------------------------------------- the guard

_state = {"since": None}


def reset() -> None:
    """Before a run: the guard's first count marks where the run begins."""
    _state["since"] = None


def guard(connection) -> dict:
    """What a run of the guesses must leave as it is: every address that
    is not a guess of ours, all columns; of our guesses made before the run,
    every column but the confidence and the method of the unchecked ones
    (--again); every check but the ones it makes (checker "domain", after
    it began); every other table but its steps and its own runs."""
    if _state["since"] is None:
        _state["since"] = connection.scalar(text("SELECT clock_timestamp()"))
    since = _state["since"].isoformat()
    own = ("email", "email_check", "job_item", "discovery_run")
    parts = {table.name: table.name for table in Base.metadata.sorted_tables
             if table.name not in own}
    parts["email"] = "(SELECT * FROM email WHERE origin <> 'generated')"
    columns = [c.name for c in Base.metadata.tables["email"].columns
               if c.name not in ("confidence", "method", "updated_at")]
    parts["email_generated"] = (
        f"(SELECT {', '.join(columns)} FROM email WHERE origin = "
        f"'generated' AND created_at < '{since}')")
    parts["email_check"] = (
        f"(SELECT * FROM email_check WHERE checker <> 'domain' OR "
        f"created_at < '{since}')")
    parts["discovery_run"] = (f"(SELECT * FROM discovery_run "
                              f"WHERE source <> '{SOURCE}')")
    return discovery.checksum(connection, parts)
